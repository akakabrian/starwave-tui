"""Perf benchmarks for space-invaders-tui.

Baseline hot paths:
  * engine.tick() on a fresh wave
  * FieldView.render_line() at realistic viewport sizes
  * Full engine.snapshot()
"""
from __future__ import annotations

import asyncio
import os
import statistics
import tempfile
import time

os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp(prefix="si-perf-")

from space_invaders_tui.app import InvadersApp  # noqa: E402
from space_invaders_tui.engine import Engine  # noqa: E402


def _time_it(fn, iters: int) -> tuple[float, float]:
    """Return (median_ms, p95_ms) over `iters` runs of `fn`."""
    samples = []
    for _ in range(iters):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000)
    samples.sort()
    p50 = statistics.median(samples)
    p95 = samples[min(len(samples) - 1, int(len(samples) * 0.95))]
    return p50, p95


def bench_engine_tick() -> None:
    e = Engine(seed=42)
    p50, p95 = _time_it(e.tick, iters=2000)
    print(f"  engine.tick()         p50={p50:.3f} ms  p95={p95:.3f} ms")


def bench_snapshot() -> None:
    e = Engine(seed=42)
    p50, p95 = _time_it(e.snapshot, iters=2000)
    print(f"  engine.snapshot()     p50={p50:.3f} ms  p95={p95:.3f} ms")


async def bench_render_line() -> None:
    app = InvadersApp()
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        bv = app.field_view
        h = bv.size.height

        def paint_all_rows() -> None:
            # Clear the matrix cache so each paint is a real cost.
            if hasattr(bv, "_matrix_cache"):
                bv._matrix_cache = None
            for y in range(h):
                bv.render_line(y)

        p50, p95 = _time_it(paint_all_rows, iters=80)
        print(f"  full field paint      p50={p50:.3f} ms  p95={p95:.3f} ms "
              f"(height={h})")


def main() -> None:
    print("space-invaders-tui perf baseline")
    print("-" * 40)
    bench_engine_tick()
    bench_snapshot()
    asyncio.run(bench_render_line())


if __name__ == "__main__":
    main()
