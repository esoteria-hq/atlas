---
name: principle-prove-it-works
description: Apply before calling any task done, or before reporting a fix, build, migration, or script as working. Check the real thing directly, not a proxy.
disable-model-invocation: true
---

# Prove It Works

Verify every output by checking the real thing directly: run the feature, read the actual value, inspect the diff. Proxies (file mtimes, self-reports, cached output, "it compiles") do not count. When a check fails, suspect the observation method before the system.

In Atlas the real thing is the running app: drive the change by reading `.claude/skills/verify-atlas/SKILL.md` and following it on the user's own path, and confirm it on screen and in the engine (CI's `evidence` check, `scripts/check_pr_evidence.py`, reads the run id). Passing tests are a proxy.

Script the check when you can. A deterministic script that reruns the comparison beats a one-time look. Keep its output where the human can see it, and commit it only when the trail must be auditable later (read `.claude/skills/show-me-your-work/SKILL.md` and follow it).
