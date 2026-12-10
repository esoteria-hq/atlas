# 2026-12-09: Unattended runs report environment problems through `ReportEnvironmentProblem`

## Context

Unattended runs (`routine`, `proactive`, `wake_up`, `round`, `brief`, `connection_assessment`, `first_discovery`, `tidy_up`, `rolodex_reading`, `rolodex_check`, and `financial`) run with nobody watching a chat. When a tool, connector, or environment dependency breaks quietly:

- The run cannot file a user-facing stuck card unless the fix is one of the user actions a stuck card supports.
- Proactive run alarms in `atlas/proactive/run_metrics.py` intentionally pass `tool_failures=False` so ordinary transient tool errors do not page operators.
- Broken tools and stale environment setups can hide behind quiet run completions.

## Decision

1. **Add one unattended-only tool, `ReportEnvironmentProblem`.** It records a structured `category` (`broken_tool`, `missing_capability`, `auth_expired`, `stale_schema`, `environment_unavailable`, or `other`), an optional `tool_name`, and a short `summary`, then returns a brief acknowledgment so the run can continue or wrap up cleanly.
2. **Offer it only on unattended toolsets.** Interactive surfaces (`chat`, `compose`, `discussion`, `brief_discussion`, `sign_in`, `routine_dry_run`) and `Task` subagents do not receive it. `Task` subagents withhold it under `_RUN_CONTROLS` and report broken dependencies to their parent run.
3. **Keep reports secret-free, deduplicated, and privacy-safe.** `atlas/store/environment_problems.py` scrubs summaries and tool names through `atlas.text_security.redact_log`, deduplicates identical fingerprints over a one-hour window, prunes entries after 90 days alongside `gaps.prune`, and clears the table in `Forget everything`.
4. **Surface reports in traces and metrics.** Calling `ReportEnvironmentProblem` during a run marks `run_marks.ENVIRONMENT_PROBLEM` (queued to Langfuse), logs a structured warning, shows up chronologically in `atlas trace proactive`, and emits `atlas.environment_problems` in `atlas/proactive/run_metrics.py`.

## Consequences

- Developers and operators get a direct signal when unattended tools or environments break, without waking the user with unactionable cards or polluting interactive chat tool lists.
- Because `atlas.environment_problems` counts distinct newly opened incidents in each metric window, a repeating failure within an hour increments `occurrences` on the existing row rather than inflating alarm counts.
