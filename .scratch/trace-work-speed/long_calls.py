"""How long each single call that holds the GIL takes when a debug report masks one run: each is
one C call (a parse, a deep compare, a regex pass), so the event loop can't run until it returns.
Times them on the largest of the runs a report keeps, five times each, and prints the median.

    ATLAS_HOME=<copy of a seeded home> uv run python .scratch/trace-work-speed/long_calls.py <session>"""

import json
import statistics
import sys
import time
from contextlib import closing

from atlas import debug_report, trace_view
from atlas.store import db, run_search, traces
from atlas.text_security import CREDENTIAL_PATTERN, _PATTERNS, _structured, redact_values


def timed(what: str, call) -> object:
    seconds = []
    for _ in range(5):
        began = time.perf_counter()
        result = call()
        seconds.append(time.perf_counter() - began)
    print(f"{statistics.median(seconds) * 1000:8.1f} ms  {what}")
    return result


with closing(db.open_database()) as database:
    newest = run_search.found(database, run_search.Search(session_id=sys.argv[1]), limit=50,
                              from_start=False)
    kept = debug_report._newest_that_fit(database, newest, debug_report.TRACE_BYTES)
    run = max(kept, key=lambda r: traces.run_size(database, r.id))
    exported = json.dumps(trace_view.exported(database, run), indent=2, ensure_ascii=False)
    text = trace_view.shown(database, run)
print(f"run {run.id}: trace.json part {len(exported):,} chars, trace.txt part {len(text):,}")
parsed = timed("json.loads of the run's trace.json part", lambda: json.loads(exported))
scrubbed = timed("_structured over it (Python, lets the GIL go)", lambda: _structured(parsed))
timed("scrubbed != original (one deep compare in C)", lambda: scrubbed != parsed)
timed("json.dumps of it (C encoder)", lambda: json.dumps(scrubbed, ensure_ascii=False))
timed("redact_values over trace.txt part", lambda: redact_values(text))
timed("CREDENTIAL_PATTERN.sub over trace.txt part", lambda: CREDENTIAL_PATTERN.sub("x", text))
for number, pattern in enumerate(_PATTERNS):
    timed(f"_PATTERNS[{number}].sub over trace.txt part",
          lambda pattern=pattern: pattern.sub("x", text))
