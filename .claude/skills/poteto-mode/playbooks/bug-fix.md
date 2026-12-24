# Bug fix

**You own this task. Plan, review, verify.** Hand the investigation and the fix to subagents and
stay in the lead: you reproduce, brief, read their evidence and diffs, and prove the result
(poteto-mode's Subagents).

Be scientific: every shipped line traces to runtime evidence. A change that "might help" is a
hypothesis, not a fix, and doesn't ship. When evidence refutes a hypothesis, revert what it
motivated. The smallest change the evidence justifies ships.

1. **Reproduce it yourself** with `verify-atlas` on the path the user took, and see it go wrong
   twice before calling it reproduced. If it won't show, build the trigger (a fixture, a seeded
   world, a scripted model answer) until it does. No reproduction means no fix: ask, with the
   specific reason no run can reach it, after driving as far as runs go.
2. **Hand the hunt to subagents.** Seed the candidate causes with `how` over the area and `why`
   for its history. Brief each subagent with the goal, the reproduction (run id, steps, what went
   wrong) and the candidates it owns, and have it narrow them with runtime evidence (logs, `rpc`
   reads, stored state, instrumentation read as the code runs) per the `diagnosing-bugs` skill:
   each pass takes the split that rules out the most. Independent candidates go to subagents side
   by side, within the Mac's capacity (`list.md`, Capacity). Each reports evidence, not a verdict.
   Read the evidence yourself. Done when you can name the first wrong step and show the evidence
   for it.
3. **Plan the fix.** If it crosses a function boundary, run `architect` first. The fix covers the
   first wrong step and every place with the same fault, not just the one reported.
4. **Hand the fix to one subagent** with a specific scope: the first wrong step and its evidence,
   the places with the same fault, the files it may touch, and a branch started from the task's
   branch. It commits a test that fails for the reason the user saw (the `tdd` skill), then the
   smallest change that makes it pass, so the failing test lands before the fix in history
   (**sequence-verifiable-units**). Review its diff yourself before taking its commits onto the
   task's branch. When two fixes resting on one belief have failed, apply **attack-the-premise**
   before briefing a third.
5. **Prove it yourself** per poteto-mode's Proof in Atlas. The original reproduction now passes on
   the same path. "Inconclusive" or a different path is not a pass: say so.
6. **Save an escaped real-app bug for nightly CI.** When the defect slipped past unit, API, and
   renderer tests and only reproduces in the built Electron and engine app on the scripted Linux
   fixture, lock it into `infra/verify-linux/explore.sh suite` before hand-off:
   - Bombadil rule violation: replay and save the shortest verified trace at
     `infra/verify-linux/regressions/<case>/trace.jsonl` per
     [the Linux explore guide](../../../../infra/verify-linux/README.md#reproduce-a-failure), then
     prove it passes after the fix with
     `V=infra/verify-linux/verify infra/verify-linux/explore.sh --reproduce infra/verify-linux/regressions/<case>`.
     The suite replays saved traces automatically.
   - Behavioral or cross-process bug: add the check to an existing
     `infra/verify-linux/explore-<name>.mjs` probe (or add a new `explore-<name>.mjs` and register
     `<name>` in `.claude/skills/verify-atlas/explore-run.mjs` and `infra/verify-linux/explore.sh`),
     then prove it passes with `V=infra/verify-linux/verify infra/verify-linux/explore.sh <name>`.
   - Skip this step when a PR-level unit, API, or renderer test already catches the bug.
7. **Hand-off** (poteto-mode).

**Reply:** what was broken, the first wrong step and its evidence, the fix, whether a nightly
explore regression was added or skipped (and why), and the proof: the reproduction failing before
and passing after, with run ids.
