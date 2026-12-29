---
name: formal-page-screen
description: "Check a change to cloud_computer's PageScreen / PageLens stream-generation and crisp-frame gating, Control ownership/input isolation, or OwnAgentJobs / LocalTerminal teardown against the TLA+ model in formal/page_screen. Use when `scripts/formal.py covers` names it, or when changing tab switching, CrispFrame capture, Take over / Hand back input gating, or coding-job stop/receipt teardown."
disable-model-invocation: true
---

# The PageScreen and task teardown model

`formal/page_screen/PageScreen.tla` describes one task's live browser pane (`PageScreens`,
`_PageScreen`, `PageLens`, `Control`) and coding-job teardown (`OwnAgentJobs._ended`,
`LocalTerminal.run`, `LocalTerminal.stop_task`) inside `cloud_computer`.

TLC checks every interleaving of Atlas starting and finishing browser steps, switching tabs, the
user pressing Take over and Hand back, opening and closing the Screen pane, resizing the viewport,
switching tabs, aiming `PageLens` and bumping `stream_gen`, streaming JPEG frames, starting and
settling `CrispFrame` PNG captures, queuing and dispatching viewer input, and tearing down a coding
job while `LocalTerminal.stop_task` fires (two tabs, `MaxGen = 3`, `MaxView = 2`, input queue and
coding-job teardown enabled; 131,880 distinct states, ~4 seconds).

The properties, in the user's words:

- **NoStaleFrameAfterTabOrGenSwitch**: a crisp PNG captured before a tab switch, screencast
  restart (`stream_gen` change), or viewport resize never overwrites the new tab or resized stream
  in the Screen pane.
- **InputOnlyWhileUserHoldsTask**: viewer clicks, keys, and tab commands reach Chrome only while
  the user holds control (`Control._holder == "rep"`) and any in-flight Atlas browser step has
  drained (`Control._active == 0`).
- **PressNeverMeetsAScaledPage**: the user's press never reaches a page Chrome has scaled for a
  crisp picture, where it would land away from where they pressed.
- **LayoutOutlastsPicture**: a new layout is never set on a page while its crisp picture is under
  way, because Chrome then puts back the layout from before the picture.
- **AuthClearedBeforeTerminalReceipt**: a Codex coding job that failed because its login expired
  (`trouble == "not_signed_in"`) never writes a terminal receipt before its `auth.json` clear step
  has run.
- **StopNeverCancelsWatcherReceipt**: stopping a task (`LocalTerminal.stop_task`) cancels only the
  child command execution task, never the caller's coding-job watcher task that writes the terminal
  receipt.
- **ViewerEventuallySeesCurrentTab** (liveness): while the user keeps the Screen pane open on a
  stable target tab within the stream generation bound, the follower eventually aims the lens at
  that tab.
- **StoppedJobReachesTerminalReceipt** (liveness): once a coding job enters teardown, it eventually
  writes its terminal receipt even if `LocalTerminal.stop_task` fires during cleanup.

## Historical bugs this model guards

1. **NoStaleFrameAfterTabOrGenSwitch** (fixed in `a024d6301`): `_PageScreen._capture_settled`
   checked `self._view == expected_view` after awaiting `lens.capture_crisp()`, but did not check
   whether `(lens.tab, lens.stream_gen)` changed while the screenshot was in flight. Switching tabs
   or restarting the screencast could let an old PNG overwrite the new tab.
2. **AuthClearedBeforeTerminalReceipt** (fixed in `73f03166c`): `OwnAgentJobs._ended` previously
   awaited `self._receipts.end(...)` before running `rm -f "$HOME/.local/share/atlas-codex/home/auth.json"`,
   letting a follow-up retry observe the expired auth file.
3. **StopNeverCancelsWatcherReceipt** and **StoppedJobReachesTerminalReceipt** (fixed in
   `d6286bcdc`): `LocalTerminal.run` previously registered `asyncio.current_task()` in `self._calls`.
   Calling `stop_task` while `OwnAgentJobs._ended` awaited `self._terminal.run(...)` cancelled the
   watcher task itself, preventing `self._receipts.end(...)` from running. `LocalTerminal.run` now
   tracks a child execution task and returns `Command(stopped=True)` when only the child is
   cancelled.

## Does the change touch it

`formal/page_screen/covers.json` lists the covered methods across:

- `cloud_computer/cloud_computer/page_screen.py`
- `cloud_computer/cloud_computer/page_screen_lens.py`
- `cloud_computer/cloud_computer/screen.py`
- `cloud_computer/cloud_computer/own_agent_jobs.py`
- `cloud_computer/cloud_computer/terminal.py`

`scripts/formal.py covers` (in `python-static` and `scripts/check changed`) fails whenever any
covered method changes after `covers.json`'s `sync` commit. A change elsewhere that alters how
`PageScreens` gates input, tracks `stream_gen`, switches tabs, clears Codex auth, or cancels tasks
touches it too: read the action table below and check.

## Run it

```
uv run python scripts/formal.py check page_screen
```

This checks `formal/page_screen/PageScreen.tla` with TLC and then applies each single-edit fault in
`formal/page_screen/breaks.json`, verifying that TLC reports the expected violated property for
every fault.

The paired Hypothesis state machine test exercises the real `PageScreens` / `_PageScreen` with the
typed `FakeLens`:

```
(cd cloud_computer && uv run --locked pytest -q tests/test_page_screen_state_machine.py)
```

## Read a violation

TLC prints the shortest trace to the bad state. Read every result with
[`.claude/skills/statechart/SKILL.md`](../statechart/SKILL.md) and follow it. Retell each path in
plain words: the steps in order, each named after the function or event in this repo that takes it,
and the state after each one.

| Action | Code |
|---|---|
| `AtlasStepStarts`, `AtlasStepEnds` | `Control.automation` (`cloud_computer/cloud_computer/screen.py`) entering and leaving the automation context (`_active`, `_drained`) |
| `AtlasSwitchesTab` | Atlas's browser step changing `chrome.screen.front_tab` |
| `UserTakesOver` | `Control.take_over_safely` switching `_holder` to `"rep"` and waiting for `_drained` |
| `UserHandsBack` | `_PageScreen.handed_back` and `Control.hand_back_safely` bringing the user's tab to front, clearing `_user_tab`, and returning `_holder` to `"atlas"` |
| `ViewerConnects`, `ViewerDisconnects` | `PageScreens.serve` joining `_PageScreen` and stopping `_PageScreen` when the last viewer leaves |
| `ViewerResizes` | `_PageScreen.viewed` updating `_view` and clearing cached crisp frames |
| `UserSwitchesTab` | `_PageScreen._do` (`TabAction`) or `_PageScreen._opened` updating `_user_tab` |
| `LookAim` | `_PageScreen._look` calling `PageLens.aim`, stopping the old screencast, updating `tab`/`fit`, and incrementing `stream_gen`; a new layout for the same tab waits for `PageLens._picturing` |
| `ScreencastFrame` | `_PageScreen._framed` receiving a JPEG frame for the current `(lens.tab, lens.stream_gen)` and bumping `_seq` |
| `StartCrispCapture`, `FinishCrispCapture` | `_PageScreen._capture_settled` snapshotting `(lens.tab, lens.stream_gen)` and `_view`, awaiting `lens.capture_crisp()`, and dropping stale PNGs |
| `ViewerSendsInput` | `PageScreens.serve` gating viewer input on `Control.may_input` before `_PageScreen.put` |
| `WorkDispatchesInput` | `_PageScreen._work` waiting for `PageLens.picture_taken`, then re-checking `Control.may_input` before `_PageScreen._do` |
| `StartCodingJob`, `JobEntersTeardown` | `OwnAgentJobs._started` and `OwnAgentJobs._looked` / `OwnAgentJobs.cancel` entering `_ended` |
| `StartAuthClear`, `SkipAuthClear`, `FinishAuthClear` | `OwnAgentJobs._ended` awaiting `LocalTerminal.run("rm -f ...auth.json", ...)` for Codex `not_signed_in` |
| `WriteTerminalReceipt` | `OwnAgentJobs._ended` awaiting `self._receipts.end(...)` |
| `StopTask` | `LocalTerminal.stop_task` cancelling tracked child executions in `LocalTerminal._calls` without cancelling the caller's watcher task |

Replay the trace against the real code step by step. If a step cannot happen in the code, the model
has drifted: fix the model and state what differed. If every step can happen, it is a real bug:
reproduce it in `cloud_computer/tests/test_page_screen_state_machine.py` or `cloud_computer/tests/`, fix the code,
and keep the property intact.

## Update it

When covered code changes:

1. Compare the diff against the action table above. Formatting, logging, or naming changes need no
   model edit: go to step 4.
2. Update `formal/page_screen/PageScreen.tla` so each action matches one atomic segment between
   `await` points in the code. Never split or merge across an `await`.
3. Change a property only when the user-facing guarantee intentionally changed, and cite the ADR or
   commit. Add a break in `formal/page_screen/breaks.json` for any new guard.
4. Run `uv run python scripts/formal.py check page_screen`, commit the code change, then run
   `uv run python scripts/formal.py covers --update` and commit only `formal/page_screen/covers.json`
   once the model matches `HEAD`.

For drift across many commits, read `.claude/skills/maintain-formal-verification-skill/SKILL.md`
and follow it.

## What it leaves out

- Multiple simultaneous viewers and `_kept` / `resume_after` reconnect handoffs (tested in Python).
- `DownloadRequest` bypass (intentional read-only download of already-completed files while Atlas
  holds control), JS dialogs (one that opens during a picture ends the wait for it), file choosers,
  media playback controls, and clipboard/paste JS.
- Multiple tasks sharing `Browsers` display capacity, freezing/thawing, and `show`/`hide` native
  window reopening.
- Non-Codex coding-job retry loops (`_starts_again`) and transcript scrubbing (`scrub_file`).
- Unbounded `stream_gen` and viewport resizes: TLC checks up to `MaxGen = 3` and `MaxView = 2`
  with two symmetric tabs (`Tabs = {"t1", "t2"}`).
