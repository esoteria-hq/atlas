---
name: implement
description: Implement a feature, bug fix, refactor, or perf change with poteto-mode and prove it in the real app with verify-atlas.
disable-model-invocation: true
---

# Implement

Build the requested change with [poteto-mode](../poteto-mode/SKILL.md) and prove it in the real app with [verify-atlas](../verify-atlas/SKILL.md).

## Workflow

1. **Run poteto-mode.** Read `.claude/skills/poteto-mode/SKILL.md` and follow the playbook that fits the task (`feature.md`, `bug-fix.md`, `refactoring.md`, or `perf-issue.md`) through its implementation and local checks (`scripts/check changed`). Work on a branch of its own, never `main`.
2. **Prove it in the real app.** Read `.claude/skills/verify-atlas/SKILL.md` and drive every case the request names in the built Atlas app, using `infra/verify-linux/verify` for scripted fixtures and the Mac for live-model or Mac-only cases. Capture before and after screenshots for any screen change and confirm side effects with read-only `rpc` or profile reads. Any failure found while driving returns to the fix step before continuing.
3. **Commit and stop.** Commit the verified work on the task branch and stop with a clean tree. Leave pushing, opening a PR, and merging to the developer, or to `full-stop` or `full-send` when asked.

## Reply

Report the outcome with evidence:

- What changed for the user and which playbook ran.
- The local checks that ran (`scripts/check changed` and any desktop or cloud-computer check).
- The `verify-atlas` run id, fixture or live mode, each case driven, and evidence paths (or the concrete reason a case could not be driven).
- What is done and what is left to do.
