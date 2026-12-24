---
name: implement
description: Implement a feature, bug fix, refactor, or perf change with poteto-mode and prove it in the real app with verify-atlas.
disable-model-invocation: true
---

# Implement

Build the requested change with [poteto-mode](../poteto-mode/SKILL.md) and prove it in the real app with [verify-atlas](../verify-atlas/SKILL.md).

## Workflow

1. **Run poteto-mode.** Read `.claude/skills/poteto-mode/SKILL.md` and follow the playbook that fits the task (`feature.md`, `bug-fix.md`, `refactoring.md`, or `perf-issue.md`) on a branch of its own, never `main`, through its implementation, local checks (`scripts/check changed`), and Proof in Atlas.
2. **Prove it in the real app.** Follow `poteto-mode`'s Proof in Atlas and `.claude/skills/verify-atlas/SKILL.md` in full:
   - Write the full case list before driving (happy paths plus empty, loading, error, reload/restart, cancel/Undo/`$V fault`, and narrow/theme cases).
   - Dispatch a fresh independent verifier subagent for non-trivial changes; single-file localized edits can verify directly.
   - Run `look.sh` across `Light,Dark,Obsidian` and capture before and after screenshots whenever `desktop/src/renderer/` changes (plus `$V record` for animations, timing, or multi-step flows).
   - Open and inspect every saved PNG and `$V frames` contact sheet yourself before calling verification passed (plus `$V audio-check` for audio features); fix any defect found and re-verify.
   - When a bug fix caught an escaped real-app defect that unit, API, or renderer tests missed, save a permanent nightly regression under `infra/verify-linux/regressions/<case>/trace.jsonl` or `infra/verify-linux/explore-*.mjs` per `bug-fix.md`.
3. **Commit and stop.** Commit the verified work on the task branch and stop with a clean tree (keep `.verify/` evidence on disk; do not push or publish unless asked, or under `full-stop` or `full-send`).

## Reply

Report the outcome with evidence (including the playbook's required sections):

- What changed for the user and which playbook ran.
- The local checks that ran (`scripts/check changed`, any desktop or cloud-computer check, and `look.sh` if UI changed).
- Whether an independent verifier subagent ran, or why the change was a single-file localized edit.
- The `verify-atlas` run id, fixture or live mode, every happy path and edge case outcome (driven with evidence, `n/a: <reason>`, or unverified/failed with its concrete precondition), evidence paths, and what you observed when inspecting the screenshots or extracted video frames.
- What is done and what is left to do.
