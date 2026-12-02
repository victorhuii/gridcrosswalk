import argparse
import csv
import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from .ranking import METHODS
from .retrieval import Query, RetrievalError, explain, suggest
from .review import record_decision
from .sources import SOURCES, cache_source, load_sources
from .storage import active_snapshot, ingest, open_snapshot, probe


def main():
    parser = argparse.ArgumentParser(prog="python3 -m gridcrosswalk")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor")
    fetch = commands.add_parser("fetch")
    fetch.add_argument("--lock", type=Path, default=SOURCES)
    fetch.add_argument("--mapping-file", type=Path)
    fetch.add_argument("--taxonomy-file", type=Path)
    build = commands.add_parser("build")
    build.add_argument("--lock", type=Path, default=SOURCES)
    commands.add_parser("inspect")
    search = commands.add_parser("suggest")
    search.add_argument("row_text")
    search.add_argument("--legacy-schedule")
    search.add_argument("--year", type=int)
    search.add_argument("--snapshot")
    search.add_argument("--row-number", type=int)
    search.add_argument("--native-group")
    search.add_argument("--method", choices=METHODS, default="hybrid")
    search.add_argument("--min-score", type=float, default=0.42)
    search.add_argument("--min-margin", type=float, default=0.08)
    search.add_argument("-k", type=int, default=3)
    detail = commands.add_parser("explain")
    detail.add_argument("query_id")
    detail.add_argument("candidate_id", type=int)
    detail.add_argument("--snapshot", required=True)
    review = commands.add_parser("record-decision")
    review.add_argument("query_id")
    review.add_argument("action", choices=("accept", "reject", "defer"))
    review.add_argument("--snapshot", required=True)
    review.add_argument("--candidate-id", type=int)
    review.add_argument("--supersedes", type=int)
    commands.add_parser("serve")
    args = parser.parse_args()
    try:
        if args.command == "doctor":
            result = {"python": sys.version.split()[0], "sqlite": probe(), "fts5": True}
        elif args.command == "fetch":
            result = {
                name: cache_source(args.data_dir, source, getattr(args, f"{name}_file"))
                for name, source in load_sources(args.lock).items()
            }
        elif args.command == "build":
            result = ingest(args.data_dir, load_sources(args.lock))
        elif args.command == "suggest":
            fields = {key: value for key, value in vars(args).items() if key not in {"data_dir", "command"}}
            result = suggest(args.data_dir, Query(**fields))
        elif args.command == "explain":
            result = explain(args.data_dir, args.query_id, args.candidate_id, args.snapshot)
        elif args.command == "record-decision":
            result = record_decision(
                args.data_dir, args.query_id, args.snapshot, args.action, args.candidate_id, args.supersedes,
            )
        elif args.command == "serve":
            try:
                from .mcp_server import create_server
            except ModuleNotFoundError as error:
                if error.name != "mcp":
                    raise
                print("serve: install requirements-mcp.txt in the active environment", file=sys.stderr)
                return 1
            create_server(args.data_dir.resolve()).run(transport="stdio")
            return 0
        else:
            result, path = active_snapshot(args.data_dir)
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != result["database_sha256"]:
                    raise ValueError("snapshot database checksum mismatch; rebuild from the verified sources")
            with closing(open_snapshot(path)) as connection:
                if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise ValueError("snapshot failed SQLite quick check")
                if connection.execute("PRAGMA user_version").fetchone()[0] != result["schema_version"]:
                    raise ValueError("snapshot schema version differs from manifest")
                result["database"] = str(path)
        print(json.dumps(result, indent=2, sort_keys=True))
    except RetrievalError as error:
        print(json.dumps({"error": error.details}), file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, csv.Error, sqlite3.Error) as error:
        print(f"{args.command}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
