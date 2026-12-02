import argparse
import asyncio
import csv
import importlib.metadata
import io
import json
import math
import platform
import random
import resource
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict, replace
from datetime import timedelta
from pathlib import Path
from statistics import median

from gridcrosswalk.retrieval import explain, suggest
from gridcrosswalk.sources import atomic_write, cache_source, digest, json_bytes
from gridcrosswalk.storage import open_snapshot

from .dataset import CONFIG, load_dataset


def percentile(values, proportion):
    return sorted(values)[max(0, math.ceil(len(values) * proportion) - 1)]


def summary(samples, seconds=None):
    report = {"attempted": len(samples), "successful": sum(ok for _, ok in samples)}
    values = [elapsed for elapsed, _ in samples]
    report.update(p50_ms=median(values) * 1000, p95_ms=percentile(values, 0.95) * 1000)
    if seconds:
        report.update(wall_seconds=seconds, successful_per_second=report["successful"] / seconds)
    return report


def timed(operation):
    started = time.perf_counter()
    try:
        ok = operation()
    except (OSError, ValueError, subprocess.SubprocessError):
        ok = False
    return time.perf_counter() - started, bool(ok)


def rss_bytes():
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value if sys.platform == "darwin" else value * 1024


def cli_suggest(root, query):
    return json.loads(subprocess.check_output(
        [sys.executable, "-m", "gridcrosswalk", "--data-dir", str(root), "suggest", query.row_text,
         "--legacy-schedule", query.legacy_schedule, "--year", str(query.year), "--row-number",
         str(query.row_number), "--snapshot", query.snapshot, "-k", str(query.k)],
        text=True, timeout=10,
    ))


def local_batch(root, queries, packets, workers):
    pairs = list(zip(queries, packets, strict=True))

    def request(pair):
        query, packet = pair
        return timed(lambda: suggest(root, query) == packet)

    began = time.perf_counter()
    if workers == 1:
        samples = [request(pair) for pair in pairs]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            samples = list(pool.map(request, pairs))
    return summary(samples, time.perf_counter() - began)


async def mcp_batch(root, queries, expected):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    samples = {"suggest": [], "explain": []}
    setup = StdioServerParameters(command=sys.executable, args=[
        "-m", "gridcrosswalk", "--data-dir", str(root), "serve",
    ])
    with tempfile.TemporaryFile(mode="w+") as stderr:
        startup = time.perf_counter()
        async with asyncio.timeout(120), stdio_client(setup, errlog=stderr) as pipes:
            async with ClientSession(*pipes, read_timeout_seconds=timedelta(seconds=5)) as session:
                info = await session.initialize()
                startup_ms = (time.perf_counter() - startup) * 1000
                for query, (packet, args, detail) in zip(queries, expected, strict=True):
                    started = time.perf_counter()
                    response = await session.call_tool("suggest", asdict(query))
                    samples["suggest"].append((time.perf_counter() - started,
                                               not response.isError and response.structuredContent == packet))
                    if args:
                        started = time.perf_counter()
                        response = await session.call_tool("explain", args)
                        samples["explain"].append((time.perf_counter() - started,
                                                   not response.isError and response.structuredContent == detail))
    return {"initialize_ms": startup_ms, "protocol": info.protocolVersion,
            **{name: summary(values) for name, values in samples.items() if values}}


def index_size(path):
    with closing(open_snapshot(path)) as db:
        try:
            return dict(db.execute("SELECT name, sum(pgsize) FROM dbstat GROUP BY name"))
        except sqlite3.OperationalError:
            return None


def build_worker(root, sources):
    worker = """import json,sys,time
from pathlib import Path
from benchmark.systems import rss_bytes
from gridcrosswalk.storage import ingest
started = time.perf_counter()
result = ingest(Path(sys.argv[1]), json.load(sys.stdin))
print(json.dumps({"seconds": time.perf_counter()-started, "peak_rss_bytes": rss_bytes(),
                  "snapshot": result["snapshot"], "database_bytes": result["database_bytes"],
                  "database_sha256": result["database_sha256"]}))
"""
    began = time.perf_counter()
    response = subprocess.run([sys.executable, "-c", worker, str(root)], input=json.dumps(sources),
                              check=True, capture_output=True, text=True, timeout=60)
    return json.loads(response.stdout) | {"process_wall_seconds": time.perf_counter() - began}


def build_trials(root, inputs, repeats):
    mapping = (root / "raw" / inputs["mapping"]["sha256"]).read_bytes()
    reader = csv.reader(io.StringIO(mapping.decode("utf-8-sig"), newline=""))
    header = next(reader)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(header)
    first = next(reader)
    first[header.index("row_literal")] += " (synthetic update)"
    writer.writerow(first)
    writer.writerows(reader)
    changed = output.getvalue().encode()
    refresh = {"taxonomy": inputs["taxonomy"], "mapping": inputs["mapping"] | {
        "url": "synthetic:single-legacy-literal-edit", "revision": "benchmark-fixture",
        "bytes": len(changed), "sha256": digest(changed),
    }}
    builds, updates = [], []
    for _ in range(repeats):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            shutil.copytree(root / "raw", target / "raw")
            builds.append(build_worker(target, inputs))
            source_file = target / "edited.csv"
            source_file.write_bytes(changed)
            started = time.perf_counter()
            reused = cache_source(target, refresh["taxonomy"])
            cache_source(target, refresh["mapping"], source_file)
            cache_seconds = time.perf_counter() - started
            result = build_worker(target, refresh)
            if builds[-1]["snapshot"] == result["snapshot"] or reused["sha256"] != inputs["taxonomy"]["sha256"]:
                raise ValueError("synthetic refresh did not publish a new snapshot with the original taxonomy")
            updates.append(result | {"cache_prepare_seconds": cache_seconds, "unchanged_source_objects_reused": 1})
    return {"fresh_index_from_cached_sources": builds, "synthetic_one_row_update": updates}


def sysctl(key):
    if sys.platform != "darwin":
        return None
    process = subprocess.run(["/usr/sbin/sysctl", "-n", key], capture_output=True, text=True, timeout=5)
    return process.stdout.strip() or None


def run(root, config):
    manifest, path, _, _, cases = load_dataset(root, config, {"development"})
    sample = random.Random(31).sample(cases["development"], config["systems_sample"])
    unique = [replace(case.query, k=3) for case in sample]
    queries = unique * config["systems_repeats"]
    expected = [suggest(root, query) for query in unique]
    fresh = [timed(lambda: cli_suggest(root, query) == packet)
             for query, packet in zip(unique[:config["fresh_process_sample"]], expected, strict=False)]
    local = {}
    for method in ("exact", "jaccard", "bm25", "hybrid"):
        payload = [replace(query, method=method) for query in queries]
        levels = config["workers"] if method == "hybrid" else [1]
        packets = [suggest(root, query) for query in payload[:len(unique)]] * config["systems_repeats"]
        local[method] = {str(workers): local_batch(root, payload, packets, workers) for workers in levels}
    reference = []
    for packet in expected:
        if packet["candidates"]:
            args = {"query_id": packet["query_id"], "snapshot": packet["snapshot"],
                    "candidate_id": packet["candidates"][0]["candidate_id"]}
            reference.append((packet, args, explain(root, **args)))
        else:
            reference.append((packet, None, None))
    mcp = asyncio.run(mcp_batch(root, queries, reference * config["systems_repeats"]))
    return {
        "environment": {
            "machine": platform.machine(), "model": sysctl("hw.model"), "cpu": sysctl("machdep.cpu.brand_string"),
            "cpu_count": sysctl("hw.ncpu"), "ram_bytes": sysctl("hw.memsize"), "os": platform.platform(),
            "python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
            "mcp_sdk": importlib.metadata.version("mcp"),
            "timer": "perf_counter elapsed time", "os_page_cache": "warm or uncontrolled; no flush",
        },
        "snapshot": manifest["snapshot"], "database_sha256": manifest["database_sha256"],
        "database_bytes": path.stat().st_size, "sqlite_page_usage_bytes": index_size(path),
        "dataset_rows": manifest["counts"], "configuration_sha256": digest(json_bytes(config)),
        "workload": {"queries": len(unique), "repeats": config["systems_repeats"], "result_depth": 3,
                     "sample_sha256": digest(json_bytes([case.row_id for case in sample])), "sample_seed": 31},
        "fresh_cli_process": summary(fresh), "local_service": local,
        "mcp_stdio": mcp, "builds": build_trials(root, manifest["inputs"], config["systems_repeats"]),
        "benchmark_parent_peak_rss_bytes": rss_bytes(),
        "query_cache": "absent",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    atomic_write(args.output, json_bytes(run(args.data_dir.resolve(), json.loads(CONFIG.read_text()))))
