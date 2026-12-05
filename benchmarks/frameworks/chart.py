"""Render the cold-start comparison chart from results.json (for the blog/README)."""

import json
import math
from pathlib import Path

import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
data = json.loads((HERE / "results.json").read_text())
res, meta = data["results"], data["meta"]

FW = [
    ("lambroute", "lambroute", "#257de0"),
    ("powertools", "Powertools", "#f47230"),
    ("fastapi", "FastAPI + Mangum", "#00b894"),
]
PANELS = [("basic", "Basic API (no Pydantic)"), ("validated", "With Pydantic validation + Swagger")]
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11})
fig, axes = plt.subplots(1, 2, figsize=(12, 3.9), sharex=True, gridspec_kw={"wspace": 0.55})
xmax = max(res[f"{f}_{s}"]["cold_total_ms"]["median"] for f, *_ in FW for s, _ in PANELS) * 1.55

for ax, (sc, title) in zip(axes, PANELS, strict=True):
    vals = [res[f"{f}_{sc}"]["cold_total_ms"]["median"] for f, *_ in FW]
    base = vals[0]
    ys = list(range(len(FW)))[::-1]
    ax.barh(ys, vals, height=0.56, color=[c for *_, c in FW], edgecolor="white", linewidth=2)
    for y, v, (f, _label, _) in zip(ys, vals, FW, strict=True):
        ratio = "" if f == "lambroute" else f"  ({v / base:.1f}\u00d7 slower)"
        ax.text(
            v + xmax * 0.012,
            y,
            f"{math.floor(v + 0.5)} ms{ratio}",
            va="center",
            color=INK,
            fontsize=10,
        )
    ax.set_yticks(ys, [label for _, label, _ in FW], color=INK)
    ax.set_title(title, loc="left", color=INK, fontsize=12, fontweight="bold", pad=10)
    ax.set_xlim(0, xmax)
    ax.xaxis.grid(True, color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(axis="x", colors=INK2)
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel("milliseconds (lower is better)", color=INK2, fontsize=9.5)

fig.suptitle(
    "Cold start of Python Lambda API frameworks (import + app setup + first request)",
    x=0.01,
    y=0.97,
    ha="left",
    color=INK,
    fontsize=13,
    fontweight="bold",
)
fig.text(
    0.01,
    0.02,
    f"Median of {meta['cold_runs']} fresh interpreters, Python {meta['python']}, "
    f"{meta['platform']}. Excludes Lambda runtime startup. Reproduce: benchmarks/frameworks/run.py",
    color=INK2,
    fontsize=8.5,
)
fig.subplots_adjust(left=0.13, right=0.98, top=0.80, bottom=0.2)
fig.savefig(HERE / "cold-start.png", dpi=200, facecolor="white")
print("wrote", HERE / "cold-start.png")
