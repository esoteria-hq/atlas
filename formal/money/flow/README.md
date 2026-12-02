# Buying something for you

Atlas proposes a purchase on a money card; the user approves it with their passkey (Ramp Agent
Card) or allows it in Link, or declines it. Atlas then pays once on the site, and the purchase
ends paid, not paid with nothing charged, or not known until the user says whether it went.

The chart is drawn from `formal/money/Money.tla` with `Flow.cfg` (no restart, no Forget
everything) and `view.ts`. To draw it again, from the repo root:

```
read -r JAVA TLA2TOOLS <<X
$(python3 -c 'import sys; sys.path.insert(0, "scripts"); import formal; print(*formal.install())')
X
export JAVA TLA2TOOLS
.claude/skills/statechart/scripts/statechart formal/money/Money.tla --config formal/money/flow/Flow.cfg --view formal/money/flow/view.ts --out <scratch folder>
```

Then copy `chart.mmd` and `report.md` from the scratch folder here.

The chart hides only the step that keeps an ended purchase where it is (`Done`). It doesn't draw
the steps that stay in one of its states: the passkey's touch before Approve, Link's own deny or
expiry before Atlas asks Link, Atlas asking Link while it still waits, getting the one-time card
and filling the checkout, the site's answer before Atlas hears it, an answer that comes too late,
and Atlas's Link check being cut off.
