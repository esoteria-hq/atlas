"""Whether a run's Trace size, summed in SQL from what the store keeps, tracks the bytes a debug
report writes for it (trace.txt and trace.json), and what the sum costs, newest run first.

    ATLAS_HOME=<copy of a seeded home> uv run python .scratch/trace-work-speed/estimate.py <session> [runs]"""

import json
import sqlite3
import sys
import time
from contextlib import closing

from atlas import trace_view
from atlas.store import db, run_search

SUM = (
    "SELECT (SELECT coalesce(sum({n}(request) + {n}(output)), 0) FROM trace_calls WHERE run_id = ?)"
    " + (SELECT coalesce(sum({n}(trace_texts.text)), 0) FROM trace_calls"
    " JOIN trace_call_texts ON trace_call_texts.call_id = trace_calls.id"
    " JOIN trace_texts ON trace_texts.fingerprint = trace_call_texts.fingerprint"
    " WHERE trace_calls.run_id = ?)"
    " + (SELECT coalesce(sum({n}(arguments) + {n}(output)), 0) FROM trace_tool_calls"
    " WHERE run_id = ?)"
)

session, most = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 20
print("sqlite", sqlite3.sqlite_version)
with closing(db.open_database()) as database:
    found = run_search.found(database, run_search.Search(session_id=session), limit=most,
                             from_start=False)
    for run in found:
        timed = {}
        for name in ("length", "octet_length"):
            a = time.perf_counter()
            (timed[name],) = database.execute(SUM.format(n=name), (run.id,) * 3).fetchone()
            timed[name + "_ms"] = round((time.perf_counter() - a) * 1000, 1)
        written = len(trace_view.shown(database, run).encode()) + len(
            json.dumps(trace_view.exported(database, run), indent=2, ensure_ascii=False).encode()
        )
        print(f"{run.id}  written {written:>10,}  estimate {timed['octet_length']:>10,}"
              f"  ratio {written / timed['octet_length']:.2f}  length {timed['length_ms']} ms"
              f"  octet_length {timed['octet_length_ms']} ms")
