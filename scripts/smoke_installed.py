import argparse
import asyncio
import json
import sys
from datetime import timedelta
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def smoke(root):
    launch = StdioServerParameters(command=sys.executable, args=[
        "-m", "gridcrosswalk", "--data-dir", str(root.resolve()), "serve",
    ])
    async with asyncio.timeout(20), stdio_client(launch) as streams:
        async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=5)) as client:
            server = await client.initialize()
            tools = (await client.list_tools()).tools
            resource = await client.read_resource("ferc://active/manifest")
            manifest = json.loads(resource.contents[0].text)
            snapshot = manifest["snapshot"]
            result = await client.call_tool("suggest", {
                "row_text": "(413) Exp. of Elec. Plt. Leas. to Others",
                "legacy_schedule": "f1_accumdepr_prvsn", "year": 1994, "row_number": 4,
                "k": 3, "snapshot": snapshot,
            })
            packet = result.structuredContent
            if result.isError or not packet or packet["disposition"] != "suggest":
                raise RuntimeError("installed suggest failed")
            candidate = packet["candidates"][0]
            expected = "expenses_of_electric_plant_leased_to_others"
            if candidate["name"] != expected or packet["input"]["citation"]["csv_record"] != 514:
                raise RuntimeError("unexpected mapping or filing locator")
            detail = await client.call_tool("explain", {
                "query_id": packet["query_id"], "candidate_id": candidate["candidate_id"], "snapshot": snapshot,
            })
            if detail.isError or detail.structuredContent["candidate"] != candidate:
                raise RuntimeError("installed explanation disagrees with suggest")
            resource = await client.read_resource(f"ferc://snapshot/{snapshot}/concept/{candidate['candidate_id']}")
            if json.loads(resource.contents[0].text)["name"] != expected:
                raise RuntimeError("installed concept resource failed")
            absent = await client.call_tool("suggest", {"row_text": "lease", "snapshot": "f" * 64})
            if not absent.isError or absent.structuredContent["error"]["code"] != "snapshot_unavailable":
                raise RuntimeError("installed missing snapshot handling failed")
            return {"protocol": server.protocolVersion, "tools": [tool.name for tool in tools],
                    "snapshot": snapshot, "candidate": expected}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True, type=Path)
    print(json.dumps(asyncio.run(smoke(parser.parse_args().data_dir))))
