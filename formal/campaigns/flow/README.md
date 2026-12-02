# A campaign email's flow

Atlas drafts a campaign and shows the user one person's email as a draft card; the user approves
it, it waits its turn in Gmail's pace and goes out, and the user can pause, resume or stop the
campaign at any point, while a send that fails can be tried again and one Atlas can't confirm is
looked for in Sent. The chart (`chart.mmd`, with `report.md`) shows an email approved before a
Pause checked again when its turn comes, so it goes out only while the campaign runs; and after
Resume, a card made before the Pause can only be dismissed.

Made from `formal/campaigns/Campaigns.tla` with `Flow.cfg` (the mailbox route, one person, three
controls, no restart) and `view.ts`. Before 1166e12c the email went out after the Pause; that
chart marked "Going out" as breaking NothingLeavesAfterPause. From the repository root:

```
read -r JAVA TLA2TOOLS <<X
$(python3 -c 'import sys; sys.path.insert(0, "scripts"); import formal; print(*formal.install())')
X
export JAVA TLA2TOOLS
.claude/skills/statechart/scripts/statechart formal/campaigns/Campaigns.tla --config formal/campaigns/flow/Flow.cfg --view formal/campaigns/flow/view.ts --out <scratch dir>
```

then copy `chart.mmd` and `report.md` from the scratch folder here.

The chart hides these steps:

- Gmail being busy, after which Atlas waits and tries again (`Busy`): the email goes back to
  "Approved, waiting its turn", as approving it shows.
- Pausing or stopping a draft or a finished campaign: they repeat what pausing and stopping a
  running campaign show.
- Steps that stay in one chart state: Atlas checking the campaign before the wait, Gmail taking
  or refusing the email while its answer is on the way, and Resume where the email's state stays.

The launch route (one launch card, Instantly sending to everyone) has the same shape with
Instantly's pause added; it is past the chart's 500-state budget and checked by
`Campaigns.cfg` instead.
