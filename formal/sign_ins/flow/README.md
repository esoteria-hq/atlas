# The sign-in flow

Atlas hits a sign-in a saved Vault login doesn't pass, and asks the user once: a Secure Form for a
password or code, a Connect card for an app it can connect, or the Screen to sign in themselves.
The user fills it, connects, hands back, writes in the chat or stops, and Atlas carries on, or
stays stopped.

`chart.mmd` is the chart and `report.md` what the statechart command reported, drawn from
`../SignIns.tla` with `Flow.cfg` (one card, no restart) and `view.ts`. Every rule holds. A Stop
pressed while a login card's Secure Form fills used to be undone when the fill answered (the
chart's "Working again after your Stop"); since the fix that state is gone, and a Stop there ends
in "Stopped" (`../../../.claude/skills/formal-sign-ins/SKILL.md`, What it found).

Draw it again from the repo root, with a new `--out` folder, then copy `chart.mmd` and
`report.md` here:

```
read -r JAVA TLA2TOOLS <<X
$(python3 -c 'import sys; sys.path.insert(0, "scripts"); import formal; print(*formal.install())')
X
export JAVA TLA2TOOLS
.claude/skills/statechart/scripts/statechart formal/sign_ins/SignIns.tla --config formal/sign_ins/flow/Flow.cfg --view formal/sign_ins/flow/view.ts --out <scratch dir>
```

What the chart hides:

- Stop, except from "Typing what you entered" (the Stop that races a Submit) and from "Atlas
  carries on". Stop is possible from every state the work waits or works in.
- Steps that stay in one state: Atlas picking queued work up, a remap of a held value, the held
  value forgotten (its window or the upkeep pass), an answer that comes after the work ended (the
  form ends), and the fill's answer arriving while the chat already carries on.
- A form whose fill answer was lost shows as "Secure Form waits on you"; the card says the page
  may already hold what the user typed, and Submit won't type it again.
- Restarts, and a second card asked after the first: the full model (`../SignIns.cfg`) checks
  both.
