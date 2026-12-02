---
name: decompose-into-coding-jobs
description: "When the user hands Atlas a feature, bug, migration or anything bigger than one small code change (\"build the billing page and its API\", \"migrate us off the old auth\"), read this before launching: it splits the work into the fewest independently mergeable units, one coding job and pull request each, briefs and launches them in order and tracks them. One small change goes straight to a coding job (the code-changes skill)."
---

Use when the user hands you a feature, bug, migration, or any request bigger than a single small edit.

1. Restate the goal in one sentence and name what done looks like (merged PRs, a doc, a decision).
2. Split it into the fewest independently reviewable units. Each unit should produce one PR that can merge on its own. Separate backend, frontend, and infrastructure changes into different units when they touch different areas. Order units by dependency. Each job starts from the default branch, so a unit that needs another's code waits until that unit's pull request is merged.
3. For multi-unit or multi-day work, launch one coding job per unit and track them together on your task list (TodoWrite), so the units share context and status. For a single unit, one coding job is enough.
4. For each unit, write a self-contained brief: goal, repo and base branch, files or areas likely involved, acceptance criteria, how to test, and the review and draft-PR norms from memory. Launch with draft: true when the norms say pull requests open as drafts: the job's pull request opens when it reports done, and the coding agent never opens one itself.
5. Launch the jobs (CodingAgent launch, one per unit). Record each one on your task list with: unit name, the job's id, PR link once it exists, current state, and what you are waiting on.
6. Tell the user the plan in a few lines (units, order, what you need from them, if anything). Do not ask for approval on routine decomposition unless the request was ambiguous or risky.

Rules:
- Steer before you spawn. If an existing agent already has the right context, send it a follow-up (CodingAgent reply) instead of starting a new one.
- Never mark a unit done because its agent finished; done means the PR merged or the user closed it.
