# Watching and taking over Atlas's browser

The user opens the Screen pane to watch Atlas's Chrome live, takes over control while any
in-flight Atlas browser step drains, switches tabs, and hands control back when done. Live JPEG
frames stream as the page updates, then settle into a crisp PNG once the page holds still. Before
a024d6301, a crisp PNG started before a tab switch or screencast restart could land on the new tab
(`NoStaleFrameAfterTabOrGenSwitch`); the stale frame is now dropped.

`chart.mmd` and `report.md` come from `formal/page_screen/PageScreen.tla` with `Flow.cfg` (two
tabs, `MaxGen = 2`, no resize, no viewer input queue, no coding job; 440 states) and `view.ts`. To
draw them again, from the repo root, into a new folder:

```
read -r JAVA TLA2TOOLS <<X
$(python3 -c 'import sys; sys.path.insert(0, "scripts"); import formal; print(*formal.install())')
X
export JAVA TLA2TOOLS
.claude/skills/statechart/scripts/statechart formal/page_screen/PageScreen.tla --config formal/page_screen/flow/Flow.cfg --view formal/page_screen/flow/view.ts --out <new folder>
```

then copy `chart.mmd` and `report.md` from it into this folder.

What the chart hides: starting a background crisp capture (`StartCrispCapture`) and dropping a
stale crisp PNG (`FinishCrispCapture` when switched), which stay inside the active screen state,
plus the 310 steps that change neither region label. The flow leaves out viewport resizes
(`MaxView = 2`), the viewer input queue (`WithInput = TRUE`), and coding-job teardown /
`LocalTerminal.stop_task` isolation (`WithCodingJob = TRUE`), all of which `formal/page_screen`
checks in `PageScreen.cfg`.
