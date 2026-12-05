---
name: interrogate
description: Adversaries try to break a change or a design, and only findings a run proves survive. Reports findings; fixes nothing.
disable-model-invocation: true
---

# Interrogate

Adversaries try to break a change or a design. A finding survives only when a run proves it.
Report the findings; don't apply fixes.

## Frame

The scope is what the developer names. Otherwise it is the branch's diff from its merge base with
`origin/main`, through the working tree. State the intent in your own words from the request, the
commits and any PR description or ticket. Ask when the intent is unclear.

## Fan out

Spawn three `general-purpose` adversaries in one message, each with `isolation: "worktree"` at the
branch head. Commit or write a patch of any uncommitted changes first, and tell each adversary how
to apply it. Give each a different angle so they don't find the same thing three times: for
example, inputs and edge cases; concurrency, retries and restarts; and the user's path in the real
app with verify-atlas (read `.claude/skills/verify-atlas/SKILL.md` and follow it). Each gets the scope, the intent and this brief:

> Break this change. Prove each finding with a run against the real code, such as a failing test
> (`scripts/test.sh <paths>`), a repro script, a `verify-atlas` run, or command output that shows
> the wrong behaviour. For a design or plan, run a prototype or probe the current tree. Keep repros
> in your own worktree. Report each finding with a title, the exact command, the output it
> printed, and the output the intent requires. Leave out anything you did not run: style, naming,
> structure, and risks that need a future change to matter. No findings is a valid result.

The limits on parallel Atlas runs are in the full-send skill's `list.md` (Capacity).

## Verify

Rerun each finding's command yourself. Keep a finding when the output shows the failure and the
failure breaks the intent; drop the rest. Merge findings that share a root cause. Adversaries find
different failures, so the result keeps every verified finding, not one adversary's list.

## Output

- **Intent**: the restatement.
- **Findings**: for each verified finding, the command, its output, how it breaks the intent, and
  the adversaries that found it. Say "no verified findings" when none survive.
- **Dropped**: for each adversary, how many findings were dropped and why.
