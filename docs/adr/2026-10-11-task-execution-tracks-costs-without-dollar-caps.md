# Task execution tracks costs without dollar caps

The rep explicitly requested removal of the $5 task-family and $100 daily profile ceilings.
Model calls, side calls, paid tools and computer admissions therefore record reservations and
settle usage without enforcing monetary task/profile limits. Stop and execution ownership remain
enforced. Remove task.limit_usd and task.allowance from the wire and the desktop controls; a new
migration removes stored task limits while preserving task history, steps and cost records.
Existing execution.task_usd/profile_day_usd keys are ignored so old profiles do not restore caps.
Previously budget-paused tasks can Continue without increasing a dollar allowance.

This supersedes the monetary admission decision in
`docs/adr/2026-10-10-paid-work-reserves-the-family-allowance.md`. Cost visibility remains useful
for measuring long-running work, but it no longer automatically stops monetary spend. The
90-call quantum, provider quotas, ingestion budgets and cloud-computer hour/window limits are
separate policies and are not removed by this change. A resource wait still uses the existing
budget wait reason on the wire.

The quantum now saves an internal checkpoint and automatically resumes the same task, as decided
in `docs/adr/2026-10-11-task-checkpoints-preserve-authorized-work.md`.
