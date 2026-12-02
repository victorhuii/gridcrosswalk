import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter, ScalarFormatter

INK = "#182c3a"
TEAL = "#087e76"
GRAY = "#718697"
GRID = "#dce6ed"
BASE = Path(__file__).with_name("results")


def layout(title, subtitle):
    fig, ax = plt.subplots(figsize=(9.2, 4.65))
    fig.subplots_adjust(left=0.32, right=0.94, top=0.74, bottom=0.20)
    fig.text(0.06, 0.91, title, color=INK, fontsize=17, fontweight="bold")
    fig.text(0.06, 0.83, subtitle, color=INK, fontsize=10)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.set_axisbelow(True)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.tick_params(axis="both", color=GRID, labelcolor=INK)
    ax.tick_params(axis="y", length=0)
    return fig, ax


def quality_chart(report, out):
    methods = (
        ("hybrid", "Full hybrid"),
        ("without_schedule", "Without schedule"),
        ("without_account", "Without account"),
        ("without_trigrams", "Without trigrams"),
        ("jaccard", "Token Jaccard"),
        ("bm25", "FTS5 BM25"),
        ("exact", "Exact name"),
    )
    count = report["methods"]["hybrid"]["queries"]
    fig, ax = layout("Held-out retrieval quality", f"PUDL crosswalk · {count} judged rows · one reference concept per row")
    for index, (key, _) in enumerate(methods):
        result = report["methods"][key]["recall"]
        first, fifth = result["1"], result["5"]
        color = TEAL if key == "hybrid" else GRAY
        ax.plot([first, fifth], [index, index], color=color, linewidth=2, alpha=0.7)
        ax.scatter(first, index, color=color, s=44, zorder=3)
        ax.scatter(fifth, index, facecolors="none", edgecolors=color, s=62, zorder=4)
    ax.set_yticks(range(len(methods)), [label for _, label in methods])
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.set_xlim(0, 1.02)
    ax.set_xlabel("Share of queries with reference retrieved", color=INK)
    fig.text(0.32, 0.047, "Solid marker  Recall@1       Open marker  Recall@5", color=INK, fontsize=9)
    fig.savefig(out, dpi=180, facecolor="white")
    plt.close(fig)


def latency_chart(report, out):
    local = report["local_service"]
    methods = [
        ("Exact name", local["exact"]["1"]),
        ("FTS5 BM25", local["bm25"]["1"]),
        ("Token Jaccard", local["jaccard"]["1"]),
        ("Hybrid · 1 worker", local["hybrid"]["1"]),
        ("Hybrid · 4 workers", local["hybrid"]["4"]),
        ("MCP suggest", report["mcp_stdio"]["suggest"]),
        ("Fresh CLI process", report["fresh_cli_process"]),
    ]
    cpu = report["environment"]["cpu"] or report["environment"]["machine"]
    steady = local["hybrid"]["1"]["attempted"]
    fresh = report["fresh_cli_process"]["attempted"]
    fig, ax = layout("Response latency by execution path",
                     f"{cpu} · {steady} requests per steady-state path · {fresh} fresh CLI processes")
    ax.set_xscale("log")
    ax.set_xticks([0.3, 1, 3, 10, 30, 100])
    ax.xaxis.set_major_formatter(ScalarFormatter())
    for index, (_, result) in enumerate(methods):
        p50, p95 = result["p50_ms"], result["p95_ms"]
        color = TEAL if index in (3, 4) else GRAY
        ax.plot([p50, p95], [index, index], color=color, linewidth=2)
        ax.scatter(p50, index, color=color, s=44, zorder=3)
        ax.scatter(p95, index, facecolors="white", edgecolors=color, s=44, zorder=4)
    ax.set_yticks(range(len(methods)), [label for label, _ in methods])
    ax.invert_yaxis()
    ax.set_xlim(min(0.18, min(item["p50_ms"] for _, item in methods) * 0.8),
                max(150, max(item["p95_ms"] for _, item in methods) * 1.2))
    ax.set_xlabel("Elapsed milliseconds (log scale)", color=INK)
    fig.text(0.32, 0.047, "Solid marker  p50       Open marker  p95", color=INK, fontsize=9)
    fig.savefig(out, dpi=180, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, default=BASE)
    options = parser.parse_args()
    quality_chart(json.loads((options.results / "quality.json").read_text()), options.results / "retrieval.png")
    latency_chart(json.loads((options.results / "systems.json").read_text()), options.results / "latency.png")
