import argparse
import csv
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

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
        else:
            result, path = active_snapshot(args.data_dir)
            with closing(open_snapshot(path)) as connection:
                if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise ValueError("snapshot failed SQLite quick check")
                result["schema_version"] = connection.execute("PRAGMA user_version").fetchone()[0]
                result["database"] = str(path)
        print(json.dumps(result, indent=2, sort_keys=True))
    except (OSError, ValueError, KeyError, csv.Error, sqlite3.Error) as error:
        print(f"{args.command}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
