"""`atlas serve` with every garbage collection of the oldest generation logged to a CSV
(`<epoch>,<milliseconds>,<objects collected>`), to tell a collection's pause from the copy's own;
with BENCH_SWITCH=<seconds>, the GIL's switch interval set to that first (CPython's is 0.005), to
tell a convoy on the GIL from the work's own long calls; with BENCH_FREEZE=<seconds>, every object
alive that long after start moved out of the collector's reach (`gc.freeze`), to see how much of
a full collection's pause the engine's start-up objects make.

    uv run python .scratch/trace-work-speed/gc_logged_serve.py <gc.csv> serve --port <port>"""

import gc
import os
import sys
import threading
import time

from atlas.cli import main

log = open(sys.argv[1], "w", buffering=1)
log.write("at,ms,collected\n")
began: list[float] = []


def timed(phase: str, info: dict[str, int]) -> None:
    if info["generation"] != 2:
        return
    if phase == "start":
        began.append(time.perf_counter())
    elif began:
        log.write(f"{time.time():.4f},{(time.perf_counter() - began.pop()) * 1000:.1f},"
                  f"{info['collected']}\n")


gc.callbacks.append(timed)
if switch := os.environ.get("BENCH_SWITCH"):
    sys.setswitchinterval(float(switch))
if freeze := os.environ.get("BENCH_FREEZE"):
    threading.Timer(float(freeze), gc.freeze).start()
main(sys.argv[2:])
