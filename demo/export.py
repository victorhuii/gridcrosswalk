import argparse
import asyncio
import json
import sys
from datetime import timedelta
from pathlib import Path
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from gridcrosswalk.sources import atomic_write, json_bytes

SNAPSHOT = "9d3e77163ebf3dc23c8673dfe1494058b363125ca0b47a0243896aefcad47171"
METHODS = ("hybrid", "bm25", "jaccard", "exact")
CASES = (
    ("Plant lease expense", "(413) Exp. of Elec. Plt. Leas. to Others", "f1_accumdepr_prvsn", 1994, 4),
    ("Electric plant total", "TOTAL Electric Plant in Service (Enter Total of lines 84 thru 87)",
     "f1_plant_in_srvce", 1994, 88),
    ("No name match", "zznqxxvkwp", None, None, None),
)


def public_candidate(candidate):
    return {key: candidate[key] for key in (
        "candidate_id", "name", "score", "features", "evidence_gaps", "evidence",
    )}


async def capture(root):
    parameters = StdioServerParameters(command=sys.executable, args=[
        "-m", "gridcrosswalk", "--data-dir", str(root.resolve()), "serve",
    ])
    async with asyncio.timeout(30), stdio_client(parameters) as streams:
        async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=5)) as client:
            server = await client.initialize()
            tools = (await client.list_tools()).tools
            resources = await client.read_resource(f"ferc://snapshot/{SNAPSHOT}/manifest")
            manifest = json.loads(resources.contents[0].text)
            if manifest["snapshot"] != SNAPSHOT:
                raise ValueError("unexpected snapshot")
            examples = []
            for title, label, schedule, year, row in CASES:
                runs = {}
                for method in METHODS:
                    request = {"row_text": label, "snapshot": SNAPSHOT, "method": method, "k": 3}
                    if schedule:
                        request.update(legacy_schedule=schedule, year=year, row_number=row)
                    start = perf_counter()
                    reply = await client.call_tool("suggest", request)
                    latency = (perf_counter() - start) * 1000
                    if reply.isError or reply.structuredContent is None:
                        raise ValueError("suggest did not return a structured result")
                    packet = reply.structuredContent
                    evidence = packet["input"]
                    if schedule and evidence["evidence_status"] != "verified":
                        raise ValueError("expected a verified legacy locator")
                    explanation = None
                    if method == "hybrid" and packet["candidates"]:
                        candidate_id = packet["candidates"][0]["candidate_id"]
                        start = perf_counter()
                        explained = await client.call_tool("explain", {
                            "snapshot": SNAPSHOT, "query_id": packet["query_id"], "candidate_id": candidate_id,
                        })
                        elapsed = (perf_counter() - start) * 1000
                        result = explained.structuredContent
                        if explained.isError or result is None or result["candidate"] != packet["candidates"][0]:
                            raise ValueError("explain disagrees with suggest")
                        explanation = {"rank": result["rank"], "candidate": public_candidate(result["candidate"]),
                                       "latency_ms": round(elapsed, 2)}
                    runs[method] = {
                        "request": request, "latency_ms": round(latency, 2),
                        "disposition": packet["disposition"], "reasons": packet["reasons"],
                        "candidate_count": packet["candidates_considered"] if method == "hybrid" else None,
                        "input": {key: evidence[key] for key in ("citation", "account_hint", "evidence_status")},
                        "candidates": [public_candidate(candidate) for candidate in packet["candidates"]],
                        "explain": explanation,
                    }
                examples.append({"title": title, "illustrative": schedule is None, "runs": runs})

    return {
        "snapshot": SNAPSHOT, "ranker": packet["ranker_version"],
        "protocol": server.protocolVersion, "counts": manifest["counts"],
        "tools": [{"name": tool.name, "description": tool.description, "schema": tool.inputSchema} for tool in tools],
        "examples": examples,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--output", type=Path, default=Path("demo/recorded.json"))
    options = parser.parse_args()
    atomic_write(options.output, json_bytes(asyncio.run(capture(options.data_dir))))
