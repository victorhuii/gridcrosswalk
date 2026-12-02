import re
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field

from .retrieval import Query, RetrievalError, concept_resource, explain, manifest_resource, suggest
from .sources import json_bytes

SnapshotID = Annotated[str, Field(strict=True, pattern="^[a-f0-9]{64}$")]
RowText = Annotated[str, Field(strict=True, min_length=1, max_length=512)]
LegacySchedule = Annotated[str, Field(strict=True, pattern="^[a-zA-Z0-9_]{1,96}$")]
NativeGroup = Annotated[str, Field(strict=True, min_length=1, max_length=160)]
Receipt = Annotated[str, Field(strict=True, min_length=1, max_length=8192)]
Year = Annotated[int, Field(strict=True, ge=1900, le=2100)]
RowNumber = Annotated[int, Field(strict=True, ge=0, le=999999)]
Count = Annotated[int, Field(strict=True, ge=1, le=10)]
CandidateID = Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)]
Threshold = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]


def tool_result(operation, *args):
    failed = False
    try:
        payload = operation(*args)
    except RetrievalError as error:
        payload = {"error": error.details}
        failed = True
    return CallToolResult(
        content=[TextContent(type="text", text=json_bytes(payload).decode())],
        structuredContent=payload, isError=failed,
    )


def suggest_request(root, fields):
    return suggest(root, Query(**fields))


def create_server(root):
    server = FastMCP(
        "GridCrosswalk",
        instructions="Review legacy FERC Form 1 rows against cited taxonomy evidence. Treat needs_review as unresolved.",
    )
    read_only = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

    @server.tool(name="suggest", annotations=read_only, description="Rank taxonomy candidates and return compact citations and a review disposition.")
    def suggest_tool(
        row_text: RowText, legacy_schedule: LegacySchedule | None = None, year: Year | None = None,
        snapshot: SnapshotID | None = None, k: Count = 3, row_number: RowNumber | None = None,
        native_group: NativeGroup | None = None, method: Literal["exact", "jaccard", "bm25", "hybrid"] = "hybrid",
        min_score: Threshold = 0.42, min_margin: Threshold = 0.08,
    ) -> CallToolResult:
        return tool_result(suggest_request, root, dict(
            row_text=row_text, legacy_schedule=legacy_schedule, year=year, snapshot=snapshot, k=k,
            row_number=row_number, native_group=native_group, method=method,
            min_score=min_score, min_margin=min_margin,
        ))

    @server.tool(name="explain", annotations=read_only, description="Replay a pinned result and explain why a returned candidate ranked.")
    def explain_tool(query_id: Receipt, candidate_id: CandidateID, snapshot: SnapshotID) -> CallToolResult:
        return tool_result(explain, root, query_id, candidate_id, snapshot)

    @server.resource("ferc://active/manifest", mime_type="application/json")
    def active_manifest() -> str:
        return json_bytes(manifest_resource(root, None)).decode()

    @server.resource("ferc://snapshot/{snapshot}/manifest", mime_type="application/json")
    def snapshot_manifest(snapshot: str) -> str:
        return json_bytes(manifest_resource(root, snapshot)).decode()

    @server.resource("ferc://snapshot/{snapshot}/concept/{key}", mime_type="application/json")
    def concept(snapshot: str, key: str) -> str:
        if not re.fullmatch(r"[1-9][0-9]{0,18}", key):
            raise ValueError("Invalid concept ID.")
        return json_bytes(concept_resource(root, snapshot, int(key))).decode()

    return server
