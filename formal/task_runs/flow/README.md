# The user's flow through one piece of work

The user asks, Atlas works, and the work ends done or failed, or waits on a card the run left
them. The user can Stop it, answer the card, or press Try again or Continue, and a stopped piece
of work stays stopped until they do.

The chart is drawn from `TaskRuns.tla` with `Flow.cfg`: two runs, two presses, no restart, no
stalled event loop and no allowance running out. Its VIEW (`FlowView`) draws states that differ
only in how each run's row ended as one. Draw it again from the repo root, with a new `--out`
folder:

```
read -r JAVA TLA2TOOLS <<X
$(python3 -c 'import sys; sys.path.insert(0, "scripts"); import formal; print(*formal.install())')
X
export JAVA TLA2TOOLS
.claude/skills/statechart/scripts/statechart formal/task_runs/TaskRuns.tla --config formal/task_runs/flow/Flow.cfg --view formal/task_runs/flow/view.ts --out <scratch dir>
```

then copy `chart.mmd` and `report.md` here.

The chart hides no step that changes what the user sees. The steps that stay in one chart state
are not drawn: a run beginning, a run proposing its card while Atlas works, a run's row getting
its ending, a run that ends after the user's Continue, and a card's action ending after a Stop.
