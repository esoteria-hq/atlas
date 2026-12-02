# What changed from the captured text

The text is the 'engineering-lead-decompose' skill of Grok Bot's marketplace template engineering-lead, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: engineering-lead-decompose description: >- Turn a request into a small set of independently shippable Cloud Agent tasks or a Project, then launch and track them. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's.

## Replaced

- "3. For multi-unit or multi-day work, create a Project so the units share context and status. For a single unit, one Cloud Agent is enough." → "3. For multi-unit or multi-day work, launch one coding job per unit and track them together on your task list (TodoWrite), so the units share context and status. For a single unit, one coding job is enough." — Cursor Projects are Cursor's own (.scratch/coding-agents/spec.md, Out of Scope); Atlas runs a coding job per unit.
- "Tell the agent to open a draft PR when it has something reviewable." → "Launch with draft: true when the norms say pull requests open as drafts: the job's pull request opens when it reports done, and the coding agent never opens one itself." — Atlas's server opens a coding job's pull request from its Work branch (spec, GitHub: a real repository, pushes through the server).
- "5. Launch the agents. Record each one on your task list with: unit name, agent or Project link, PR link once it exists, current state, and what you are waiting on." → "5. Launch the jobs (CodingAgent launch, one per unit). Record each one on your task list with: unit name, the job's id, PR link once it exists, current state, and what you are waiting on." — A coding job is known by its id; there is no Project.
- "send it a follow-up instead of starting a new one." → "send it a follow-up (CodingAgent reply) instead of starting a new one." — Names Atlas's follow-up.

## Added

- "Each job starts from the default branch, so a unit that needs another's code waits until that unit's pull request is merged." — A coding job's repository is the picked Repository's default branch with its history (atlas/tools/coding_repositories.py).

## Frontmatter

- `name` is decompose-into-coding-jobs, Atlas's name for the template's 'engineering-lead-decompose': a name that says what it does: the template's name carried its bot's.
- `description` was rewritten: the template's named Cursor's Cloud Agents and Projects; Atlas's says when to load it in the user's words and which sibling is for what (skills/README.md).
