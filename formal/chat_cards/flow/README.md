# The draft card flow

The user asks Atlas to email someone, and the draft waits in the chat for their Send, an edit or
Discard. Once it went or didn't, Atlas is woken in the chat to carry on, or a turn still going
reads it before its next step, or wakes the chat as it ends having missed it.

Regenerate it from the worktree root, into a new folder, then copy `chart.mmd` and `report.md`
here:

```
read -r JAVA TLA2TOOLS <<X
$(python3 -c 'import sys; sys.path.insert(0, "scripts"); import formal; print(*formal.install())')
X
export JAVA TLA2TOOLS
.claude/skills/statechart/scripts/statechart formal/chat_cards/ChatCards.tla --config formal/chat_cards/flow/Flow.cfg --view formal/chat_cards/flow/view.ts --out <new folder>
```

`Flow.cfg` leaves out a held action, the user's messages, restarts and Forget everything, to
stay under the chart's 500 states; the model's own config checks them. `step()` hides no step.
The chart doesn't draw steps that stay in one chart state: an edit to the waiting draft, a late
try landing or not, a turn's model call with nothing new to read, and a turn ending while the
draft waits or is on its way.
