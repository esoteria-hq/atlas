# Your routine and its runs

The user sets up their own routine; at its time it queues a run, Atlas takes the run up and the
run writes its document, or waits on the user. The user can pause, resume or stop the routine,
or stop one run and press Continue or Try again. Paused, a run already working goes on, and a
queued one waits for Resume. Before 1dde9ef7 a Resume pressed while a Pause still waited left
the routine shown on with its runs held (OnMeansItRuns); that state is gone from the chart.

`chart.mmd` and `report.md` come from the model in `formal/routines/Routines.tla` with
`Flow.cfg` (one run, no app events, no restart; 24 states) and `view.ts`. To draw them again,
from the repo root, into a new folder:

```
read -r JAVA TLA2TOOLS <<X
$(python3 -c 'import sys; sys.path.insert(0, "scripts"); import formal; print(*formal.install())')
X
export JAVA TLA2TOOLS
.claude/skills/statechart/scripts/statechart formal/routines/Routines.tla --config formal/routines/flow/Flow.cfg --view formal/routines/flow/view.ts --out <new folder>
```

then copy `chart.mmd` and `report.md` from it into this folder.

What the chart hides: a quiet retry coming due (`RetryWakes`), whose arrow would repeat Continue's
from "A run waiting on you" to "A run queued"; and the 5 steps that change neither label, such
as a Stop of a routine already stopped. The flow leaves out routines Atlas made for its goals,
app events, a second run (so not OneRunAtATime, which `formal/routines` checks), Edit (it changes
none of the user's own routine's states) and restarts.
