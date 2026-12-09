---
name: gardener
description: Pick one small, measurable tech-debt slice from Atlas's baselines (page effects, fixable desktop lint rules, ownerless background tasks, Any/cast density, or dead code) and burn it down cleanly under poteto-mode.
disable-model-invocation: true
---

# Gardener

Keep the codebase clean so future agents copy good patterns instead of workarounds.

1. Run `uv run python scripts/gardener.py` from the repo root.
2. Fix any zero-tolerance items first (`dead_python_modules` or `verify_feature_problems`).
3. Otherwise pick **one** small, self-contained slice that moves a tracked number strictly down:
   - Remove one or more `useEffect`s from a top file in `desktop/page-effects.json` and lower its count.
   - Fix all findings for one `"to fix first"` rule in `desktop/lint/left-off.mjs`, remove it from `LEFT_OFF`, and run `node desktop/lint/config.mjs`.
   - Move one unowned task in `scripts/check_background_tasks.py`'s `EXCEPTIONS` onto `BackgroundLoops` or `OneOffTasks` and lower the count.
   - Replace `dict[str, Any]` / `cast(` in one engine module with typed models or `TypedDict`.
4. Follow `.claude/skills/poteto-mode/SKILL.md` (`Refactoring` playbook): branch of its own, small commit, `scripts/check changed` green, and real-app proof with `verify-atlas` if user-facing UI changed.
5. Re-run `uv run python scripts/gardener.py` and report the exact before and after numbers.
6. For unattended runs, use `uv run python scripts/autonomous_fix.py --mode deterministic` (zero-LLM lint ratchet) or trigger `.github/workflows/autonomous-fix.yml` (manual dispatch, adding the `autofix` label to the rolling Gardener/Explore issue, or enabling `vars.AUTONOMOUS_FIX = 'on'`).
