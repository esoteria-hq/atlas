# A new email, its Wake-up, and the check that comes back

A new email reaches Atlas, the Decision model wakes Atlas or leaves it asleep, and the Wake-up
works and lands as a card on Needs you, a Finding or a result in Today's output, or nothing. The
Next check that Wake-up set on the Open item comes due later and comes back in the user's chat
that opened the item (a Comeback) or starts a Wake-up, and ends, or fails and tries again later.

The chart is drawn from `formal/wake_ups/WakeUps.tla` with `Flow.cfg`: two ticks, no restart, the
item with no Next check until the email's Wake-up sets one, and only the steps of this flow
(`FlowSteps`). Draw it again from the repo root, with a new `--out` folder:

```
read -r JAVA TLA2TOOLS <<X
$(python3 -c 'import sys; sys.path.insert(0, "scripts"); import formal; print(*formal.install())')
X
export JAVA TLA2TOOLS
.claude/skills/statechart/scripts/statechart formal/wake_ups/WakeUps.tla --config formal/wake_ups/flow/Flow.cfg --view formal/wake_ups/flow/view.ts --out <scratch dir>
```

then copy `chart.mmd` and `report.md` here.

`FlowSteps` leaves out the Round's Wake-up, the user's Stop, Resume, writing in the chat or
deleting it, and a run waiting on its helpers or on the user. The view hides no step that changes
the chart: the Decision model being asked and the Wake-up's admission stay in one state, as does
the email's run reading the item. "Wake-up waits to start → Left asleep" is two Decision model
calls on the one email, the second saying no before the enqueue. "Atlas picks the check up
[unless Atlas works on it]" is one run per Open item: the check waits for the email's Wake-up,
which reached the item, to end.
