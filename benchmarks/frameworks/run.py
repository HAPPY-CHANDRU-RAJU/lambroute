"""Compare lambroute, Powertools for AWS Lambda, and FastAPI + Mangum.

Each framework is installed into its own virtual environment, and every cold
sample runs in a fresh interpreter, so nothing leaks between them.

    python benchmarks/frameworks/run.py               # PyPI lambroute
    python benchmarks/frameworks/run.py --runs 50     # more cold samples
    python benchmarks/frameworks/run.py --lambroute ./dist/lambroute-*.whl

Requires `uv` (https://docs.astral.sh/uv/). Writes results.json and
results.md next to this file.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
APPS = HERE / "apps"
FRAMEWORKS = ("lambroute", "powertools", "fastapi")
SCENARIOS = ("basic", "validated")
LABELS = {"lambroute": "lambroute", "powertools": "Powertools", "fastapi": "FastAPI + Mangum"}


def requirements(framework: str, scenario: str, lambroute_spec: str) -> list[str]:
    """What a user would put in requirements.txt for each app."""
    if framework == "lambroute":
        if scenario == "basic":
            return [lambroute_spec]
        # Plain pydantic, exactly like the other frameworks. (The
        # lambroute[validation] extra also adds email-validator.)
        return [lambroute_spec, "pydantic>=2"]
    if framework == "powertools":
        return ["aws-lambda-powertools"] + (["pydantic>=2"] if scenario == "validated" else [])
    return ["fastapi", "mangum"]


def sh(*cmd: str, **kw) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw).stdout  # noqa: S603 (fixed argv, no shell)


def build_env(root: Path, name: str, reqs: list[str], python: str) -> tuple[Path, dict]:
    """Create a venv for running, plus a Lambda-style --target dir for sizing."""
    venv = root / f"venv-{name}"
    sh("uv", "venv", "-q", "--python", python, str(venv))
    py = venv / "bin" / "python"
    sh("uv", "pip", "install", "-q", "--compile-bytecode", "--python", str(py), *reqs)

    target = root / f"pkg-{name}"
    sh("uv", "pip", "install", "-q", "--python", str(py), "--target", str(target), *reqs)
    files = [
        p
        for p in target.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and ".dist-info" not in str(p.parent)
    ]
    unzipped = sum(p.stat().st_size for p in files)
    zip_path = root / f"{name}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for p in files:
            zf.write(p, p.relative_to(target))
    versions = json.loads(sh("uv", "pip", "list", "--format", "json", "--python", str(py)))
    size = {
        "unzipped_mb": unzipped / 1e6,
        "zipped_mb": zip_path.stat().st_size / 1e6,
        "files": len(files),
        "packages": {v["name"]: v["version"] for v in versions},
    }
    return py, size


def measure(py: Path, module: str, mode: str) -> dict:
    env = {"PATH": os.environ["PATH"], "PYTHONPATH": str(APPS), "PYTHONHASHSEED": "0"}
    out = sh(str(py), str(HERE / "measure.py"), module, mode, env=env, cwd=str(APPS))
    return json.loads(out.strip().splitlines()[-1])


def summarize(values: list[float]) -> dict:
    values = sorted(values)
    return {
        "median": statistics.median(values),
        "p90": values[min(len(values) - 1, round(0.9 * (len(values) - 1)))],
        "min": values[0],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--runs", type=int, default=30, help="cold-start samples per app")
    ap.add_argument("--python", default="3.13", help="Python version for the venvs")
    ap.add_argument("--lambroute", default="lambroute", help="lambroute requirement or wheel path")
    args = ap.parse_args()
    if not shutil.which("uv"):
        sys.exit("uv is required: https://docs.astral.sh/uv/")

    root = Path(tempfile.mkdtemp(prefix="lambroute-bench-"))
    apps = [(f, s) for s in SCENARIOS for f in FRAMEWORKS]
    envs, results = {}, {}
    for fw, sc in apps:
        name = f"{fw}_{sc}"
        print(f"installing {name} ...", file=sys.stderr)
        py, size = build_env(root, name, requirements(fw, sc, args.lambroute), args.python)
        measure(py, name, "cold")  # first run: discard (page cache, lazy setup)
        envs[name] = py
        results[name] = {"framework": fw, "scenario": sc, "size": size, "cold": []}

    # Interleave apps so background noise affects them all equally.
    for i in range(args.runs):
        print(f"cold run {i + 1}/{args.runs}", file=sys.stderr)
        for name, py in envs.items():
            results[name]["cold"].append(measure(py, name, "cold"))

    for name, py in envs.items():
        print(f"warm {name}", file=sys.stderr)
        warm = measure(py, name, "warm")
        r = results[name]
        r["warm_get_us"] = warm["warm_get_us"]
        r["warm_post_us"] = warm.get("warm_post_us")
        for key in ("init_ms", "first_request_ms", "cold_total_ms", "max_rss_mb"):
            r[key] = summarize([c[key] for c in r["cold"]])
        r["modules_loaded"] = r["cold"][0]["modules_loaded"]
        del r["cold"]

    py0 = next(iter(envs.values()))
    baseline_rss = float(
        sh(
            str(py0),
            "-c",
            "import resource;print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)",
        )
    )
    meta = {
        "python": sh(str(py0), "-c", "import sys;print(sys.version.split()[0])").strip(),
        "platform": f"{platform.system()} {platform.machine()}",
        "cpu": next(
            (
                line.split(":", 1)[1].strip()
                for line in Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith("model name")
            ),
            platform.processor(),
        )
        if Path("/proc/cpuinfo").exists()
        else platform.processor(),
        "cold_runs": args.runs,
        "interpreter_baseline_rss_mb": baseline_rss,
    }
    (HERE / "results.json").write_text(
        json.dumps({"meta": meta, "results": results}, indent=2) + "\n"
    )
    (HERE / "results.md").write_text(render(meta, results))
    print((HERE / "results.md").read_text())
    shutil.rmtree(root, ignore_errors=True)


def render(meta: dict, results: dict) -> str:
    lines = [
        "# Framework comparison results",
        "",
        f"Python {meta['python']}, {meta['platform']}, {meta['cpu']}. "
        f"Cold figures: median (p90) of {meta['cold_runs']} fresh interpreters. "
        f"A bare interpreter uses {meta['interpreter_baseline_rss_mb']:.1f} MB RSS.",
        "",
    ]
    for sc in SCENARIOS:
        lines += [
            f"## {sc.capitalize()} API",
            "",
            "| | Cold start (init + 1st request) | Init | 1st request | Peak RSS | Warm GET | "
            + ("Warm POST | " if sc == "validated" else "")
            + "Package (zipped / unzipped) | Modules |",
            "|---|---:|---:|---:|---:|---:|"
            + ("---:|" if sc == "validated" else "")
            + "---:|---:|",
        ]
        for fw in FRAMEWORKS:
            r = results[f"{fw}_{sc}"]
            row = [
                LABELS[fw],
                f"{r['cold_total_ms']['median']:.1f} ms ({r['cold_total_ms']['p90']:.1f})",
                f"{r['init_ms']['median']:.1f} ms",
                f"{r['first_request_ms']['median']:.1f} ms",
                f"{r['max_rss_mb']['median']:.1f} MB",
                f"{r['warm_get_us']:.0f} µs",
            ]
            if sc == "validated":
                row.append(f"{r['warm_post_us']:.0f} µs")
            row += [
                f"{r['size']['zipped_mb']:.2f} / {r['size']['unzipped_mb']:.1f} MB",
                str(r["modules_loaded"]),
            ]
            lines.append("| " + " | ".join(row) + " |")
        lines.append("")
    lines += ["## Installed versions", ""]
    for name, r in results.items():
        pk = r["size"]["packages"]
        lines.append(f"- **{name}**: " + ", ".join(f"{k} {v}" for k, v in sorted(pk.items())))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
