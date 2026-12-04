"""Routing and end-to-end benchmarks: native (Rust) vs pure-Python engine.

Run:  python tests/benchmarks/bench_routing.py [--json out.json]

Workloads are identical for both engines. Each number is the median of
several repeats, reported in microseconds per operation.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import subprocess
import sys
import time
from collections.abc import Callable

from lambroute import API, NATIVE_AVAILABLE
from lambroute.routing.engine import create_engine
from lambroute.testing import build_http_v2_event

ROUTE_COUNTS = (10, 100, 1_000, 10_000)
REPEATS = 7


def per_op_us(fn: Callable[[], None], ops: int) -> float:
    samples = []
    for _ in range(REPEATS):
        start = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - start) / ops * 1e6)
    return statistics.median(samples)


def build_table(engine: str, n: int):
    eng = create_engine(engine=engine)
    for i in range(n):
        if i % 2:
            eng.add("GET", f"/svc{i}/items/{{item_id}}/parts/{{part_id}}", i)
        else:
            eng.add("GET", f"/svc{i}/status", i)
    return eng


def bench_match(engine: str, n: int) -> dict[str, float]:
    eng = build_table(engine, n)
    last_static = f"/svc{(n - 1) - ((n - 1) % 2)}/status"
    last_dyn = f"/svc{n - 1 if (n - 1) % 2 else n - 2}/items/abc/parts/42"
    match = eng.match_route
    loops = 20_000

    def static() -> None:
        for _ in range(loops):
            match("GET", last_static)

    def dynamic() -> None:
        for _ in range(loops):
            match("GET", last_dyn)

    def miss() -> None:
        for _ in range(loops):
            match("GET", "/nope/never")

    def register() -> None:
        build_table(engine, n)

    return {
        "static_us": per_op_us(static, loops),
        "dynamic_us": per_op_us(dynamic, loops),
        "not_found_us": per_op_us(miss, loops),
        "register_per_route_us": per_op_us(register, n),
    }


def bench_e2e(engine: str, n: int) -> float:
    app = API(engine=engine)
    for i in range(n - 1):

        def h(item_id: str) -> dict[str, str]:
            return {"id": item_id}

        app.get(f"/svc{i}/items/{{item_id}}")(h)

    @app.get("/customers/{customer_id}")
    def get_customer(customer_id: str, limit: int = 10) -> dict[str, object]:
        return {"customer_id": customer_id, "limit": limit}

    event = build_http_v2_event("GET", "/customers/42", query={"limit": "5"})
    loops = 5_000

    def run() -> None:
        for _ in range(loops):
            app.resolve(event, None)

    return per_op_us(run, loops)


def import_time_ms(engine: str) -> float:
    code = (
        "import time; t=time.perf_counter(); import lambroute; "
        "from lambroute import API; API(); print((time.perf_counter()-t)*1000)"
    )
    env = {"LAMBROUTE_ENGINE": engine, "PATH": ""}
    samples = [
        float(
            subprocess.run(
                [sys.executable, "-X", "frozen_modules=on", "-c", code],
                capture_output=True,
                text=True,
                env=env,
                check=True,
            ).stdout
        )
        for _ in range(REPEATS)
    ]
    return statistics.median(samples)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", help="write results to this file")
    args = parser.parse_args()

    engines = ["python", *(["native"] if NATIVE_AVAILABLE else [])]
    results: dict[str, object] = {
        "python": platform.python_version(),
        "machine": platform.machine(),
        "platform": platform.platform(),
        "match": {},
        "end_to_end_us": {},
        "cold_import_ms": {},
    }
    for engine in engines:
        results["match"][engine] = {n: bench_match(engine, n) for n in ROUTE_COUNTS}  # type: ignore[index]
        results["end_to_end_us"][engine] = {n: bench_e2e(engine, n) for n in (10, 1_000)}  # type: ignore[index]
        results["cold_import_ms"][engine] = import_time_ms(engine)  # type: ignore[index]

    print(f"Python {results['python']} on {results['machine']}")
    print(
        f"{'routes':>7} | {'metric':<22} | "
        + " | ".join(f"{e:>10}" for e in engines)
        + (" | speedup" if len(engines) == 2 else "")
    )
    for n in ROUTE_COUNTS:
        for metric in ("static_us", "dynamic_us", "not_found_us", "register_per_route_us"):
            vals = [results["match"][e][n][metric] for e in engines]  # type: ignore[index]
            row = f"{n:>7} | {metric:<22} | " + " | ".join(f"{v:>10.3f}" for v in vals)
            if len(vals) == 2:
                row += f" | {vals[0] / vals[1]:>6.2f}x"
            print(row)
    for n in (10, 1_000):
        vals = [results["end_to_end_us"][e][n] for e in engines]  # type: ignore[index]
        row = f"{n:>7} | {'end_to_end_us':<22} | " + " | ".join(f"{v:>10.3f}" for v in vals)
        if len(vals) == 2:
            row += f" | {vals[0] / vals[1]:>6.2f}x"
        print(row)
    vals = [results["cold_import_ms"][e] for e in engines]  # type: ignore[index]
    print(f"{'-':>7} | {'import+API() ms':<22} | " + " | ".join(f"{v:>10.2f}" for v in vals))

    if args.json:
        with open(args.json, "w") as fh:
            json.dump(results, fh, indent=2)


if __name__ == "__main__":
    main()
