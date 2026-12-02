import asyncio
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import timedelta
from pathlib import Path

from gridcrosswalk.retrieval import Query, RetrievalError, suggest
from gridcrosswalk.review import record_decision
from test_retrieval import fixture


def cli(root, *args):
    return subprocess.run([sys.executable, "-m", "gridcrosswalk", "--data-dir", str(root), *args],
                          capture_output=True, text=True, check=True, timeout=10)


class ReviewTests(unittest.TestCase):
    def test_review_log_permissions_for_new_and_existing_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            snapshot = fixture(root)
            receipt = suggest(root, Query("Plant Lease"))["query_id"]
            path = root / "review.sqlite"
            old_mask = os.umask(0o022)
            try:
                record_decision(root, receipt, snapshot, "defer")
            finally:
                os.umask(old_mask)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            path.chmod(0o644)
            record_decision(root, receipt, snapshot, "defer")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM decision").fetchone(), (2,))

    def test_review_and_correction_are_local_and_append_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            snapshot = fixture(root)
            packet = json.loads(cli(root, "suggest", "Plant Lease").stdout)
            receipt = packet["query_id"]
            candidate = packet["candidates"][0]["candidate_id"]
            initial = json.loads(cli(root, "record-decision", receipt, "accept", "--snapshot", snapshot,
                                     "--candidate-id", str(candidate)).stdout)
            correction = record_decision(root, receipt, snapshot, "defer", supersedes=initial["id"])
            self.assertEqual(correction["input_sha256"], initial["input_sha256"])
            self.assertEqual(correction["supersedes"], initial["id"])
            with self.assertRaisesRegex(RetrievalError, "already has a correction"):
                record_decision(root, receipt, snapshot, "defer", supersedes=initial["id"])
            with self.assertRaisesRegex(RetrievalError, "outside"):
                record_decision(root, receipt, snapshot, "reject", 99999)
            with closing(sqlite3.connect(root / "review.sqlite")) as db:
                self.assertEqual(db.execute("SELECT action FROM decision ORDER BY id").fetchall(),
                                 [("accept",), ("defer",)])
            self.assertEqual(packet, suggest(root, Query("Plant Lease")))


@unittest.skipUnless(importlib.util.find_spec("mcp"), "install requirements-mcp.txt for stdio integration")
class MCPTests(unittest.IsolatedAsyncioTestCase):
    async def test_sdk_client_parity_resources_and_errors(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from mcp.shared.exceptions import McpError

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            snapshot = fixture(root)
            expected = json.loads(cli(root, "suggest", "(413) Plant Lease", "--snapshot", snapshot).stdout)
            candidate = expected["candidates"][0]
            server = StdioServerParameters(
                command=sys.executable, args=["-m", "gridcrosswalk", "--data-dir", str(root), "serve"],
            )
            async with asyncio.timeout(20), stdio_client(server) as streams:
                async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=5)) as session:
                    info = await session.initialize()
                    self.assertEqual(info.serverInfo.name, "GridCrosswalk")
                    tools = (await session.list_tools()).tools
                    self.assertEqual({tool.name for tool in tools}, {"suggest", "explain"})
                    self.assertTrue(all(tool.annotations.readOnlyHint for tool in tools))
                    resource_templates = (await session.list_resource_templates()).resourceTemplates
                    self.assertEqual(len(resource_templates), 2)
                    active = (await session.list_resources()).resources[0]
                    manifest = (await session.read_resource(active.uri)).contents[0]
                    self.assertEqual(json.loads(manifest.text)["snapshot"], snapshot)

                    response = await session.call_tool("suggest", {"row_text": "(413) Plant Lease", "snapshot": snapshot})
                    self.assertFalse(response.isError, response)
                    self.assertEqual(response.structuredContent, expected)
                    self.assertEqual(json.loads(response.content[0].text), expected)
                    detail = await session.call_tool("explain", {
                        "query_id": expected["query_id"], "candidate_id": candidate["candidate_id"], "snapshot": snapshot,
                    })
                    expected_detail = json.loads(cli(root, "explain", expected["query_id"], str(candidate["candidate_id"]),
                                                     "--snapshot", snapshot).stdout)
                    self.assertEqual(detail.structuredContent, expected_detail)
                    resource = (await session.read_resource(candidate["resource_uri"])).contents[0]
                    self.assertEqual(json.loads(resource.text)["name"], candidate["name"])
                    pinned = (await session.read_resource(f"ferc://snapshot/{snapshot}/manifest")).contents[0]
                    self.assertEqual(json.loads(pinned.text), json.loads(manifest.text))

                    empty = await session.call_tool("suggest", {"row_text": "!!!"})
                    self.assertEqual(empty.structuredContent["reasons"], ["no_candidates"])
                    wrong = await session.call_tool("suggest", {"row_text": "plant", "snapshot": "f" * 64})
                    self.assertTrue(wrong.isError)
                    self.assertEqual(wrong.structuredContent["error"]["code"], "snapshot_unavailable")
                    bad = await session.call_tool("suggest", {"row_text": "plant", "k": True})
                    self.assertTrue(bad.isError)
                    with self.assertRaises(McpError):
                        await session.read_resource(f"ferc://snapshot/{snapshot}/concept/99999")
                    self.assertFalse((root / "review.sqlite").exists())
