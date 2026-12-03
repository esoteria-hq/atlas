"""How long the copy's synchronous part takes for each waiting run, in the outbox's order: building
its spans (`trace_spans.run_spans`) and encoding them as httpx does (`json.dumps`), both on the
event loop in the engine. Prints the slowest items and where they fall in the queue.

    ATLAS_HOME=<seeded backlog> uv run python .scratch/trace-work-speed/item_times.py"""

import json
import statistics
import time
from contextlib import closing

from atlas.proactive import trace_spans
from atlas.store import runs
from atlas.store.db import open_database

labels = trace_spans.Labels("development", "bench")
timed: list[tuple[float, float, int, int, str]] = []
with closing(open_database()) as database:
    waiting = database.execute("SELECT run_id FROM trace_outbox ORDER BY id").fetchall()
    for position, (run_id,) in enumerate(waiting):
        run = runs.find(database, run_id)
        assert run is not None
        started = time.perf_counter()
        spans = trace_spans.run_spans(database, run, profile="bench", labels=labels)
        built = time.perf_counter()
        body = json.dumps(spans).encode()
        encoded = time.perf_counter()
        timed.append(((built - started) * 1000, (encoded - built) * 1000, position, len(body),
                      run_id))
totals = [build + encode for build, encode, *_ in timed]
print(f"items {len(timed)}: build+encode p50 {statistics.median(totals):.1f} ms,"
      f" max {max(totals):.1f} ms")
for build, encode, position, size, run_id in sorted(timed, key=lambda t: -(t[0] + t[1]))[:5]:
    print(f"  position {position}: build {build:.1f} ms, encode {encode:.1f} ms,"
          f" {size / 1e6:.2f} MB, run {run_id}")
