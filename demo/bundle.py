import argparse
import json
from pathlib import Path

ASSETS = ("index.html", "style.css", "app.js", "recorded.json", "quality.json", "systems.json", "_headers")


def bundle(output, source=Path(__file__).resolve().parent):
    files = {name: (source / name).read_bytes() for name in ASSETS}
    snapshots = {json.loads(files[name])["snapshot"] for name in ("recorded.json", "quality.json", "systems.json")}
    if len(snapshots) != 1:
        raise ValueError("Pages assets do not share one snapshot")
    output.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        (output / name).write_bytes(data)
    return tuple(files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print("Staged " + ", ".join(bundle(args.output)))
