"""What one run of a seeded chat costs a debug report: seconds to render trace.txt and trace.json,
to mask them, and their bytes raw and deflated, newest run first.

    ATLAS_HOME=<copy of a seeded home> uv run python .scratch/trace-work-speed/per_run.py <session> [runs]"""

import json
import statistics
import sys
import time
import zlib
from contextlib import closing

from atlas import trace_view
from atlas.debug_report import _masked
from atlas.store import db, run_search

session, most = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 20
rows = []
with closing(db.open_database()) as database:
    found = run_search.found(database, run_search.Search(session_id=session), limit=most,
                             from_start=False)
    for run in found:
        a = time.perf_counter()
        text = trace_view.shown(database, run)
        b = time.perf_counter()
        exported = json.dumps(trace_view.exported(database, run), indent=2, ensure_ascii=False)
        c = time.perf_counter()
        masked = _masked(text, ()) + _masked(exported, ())
        d = time.perf_counter()
        packed = len(zlib.compress(masked, 6))
        e = time.perf_counter()
        rows.append({"txt": len(text), "json": len(exported), "raw": len(masked), "zip": packed,
                     "shown_s": b - a, "exported_s": c - b, "mask_s": d - c, "deflate_s": e - d})
for key in rows[0]:
    values = [row[key] for row in rows]
    print(f"{key:<11} median {statistics.median(values):>14,.3f}  min {min(values):>14,.3f}"
          f"  max {max(values):>14,.3f}")
raw = sum(r["raw"] for r in rows)
deflated = sum(r["zip"] for r in rows)
seconds = sum(r["shown_s"] + r["exported_s"] + r["mask_s"] + r["deflate_s"] for r in rows)
print(f"runs {len(rows)}  raw {raw / 1e6:.1f} MB  deflated {deflated / 1e6:.1f} MB"
      f"  ratio {raw / deflated:.1f}  seconds {seconds:.1f}")
