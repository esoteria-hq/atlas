# What changed from the captured text

The text is the 'plan' skill of Grok Bot's marketplace template marketing-project-manager, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "The teammate roles found." — Grok's bot delegated to teammate bots; Atlas has none, so there are no teammate roles to find.
- "## State file /workspace/pm/state.md holds the setup state, one labeled line each: the current STATE pointer text on line one, then GOAL, PLAN, DESTINATION, TEAMMATES. The work items stay in items.md. Rewrite the PLAN line after every plan change: goal, date, workstream count, the next gate and its date, and the path to the file. Keep it under 480 characters. plan.md is the truth, state.md is the index, and memory holds one STATE pointer fact. When a plan change makes that pointer wrong, forget the old fact with its exact text, write the new one, and keep its exact text as the first line of state.md." — The state file and its memory pointer were how Grok's bot found its setup across runs; in Atlas the plan lives in a Project, which a later chat selects, and the template's setup skill isn't imported.

## Replaced

- "/workspace/pm/items.md, one line per item, newest change first:" → "`pm/items.md` in the Project selected for this work (project_list), one line per item, newest change first. With no Project selected, keep the plan in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept the plan in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a plan that lasts lives in a Project.
- "owner: <you or a teammate role>" → "owner: <the user or a person they named>" — Grok's bot handed work to teammate bots; in Atlas an item's owner is the user or someone the user named.
- "The owner defaults to the user when no teammate does that job." → "The owner is the user unless they named someone else for that job." — Grok's bot handed work to teammate bots; Atlas has none.
- "/workspace/pm/plan.md holds" → "`pm/plan.md`, beside it, holds" — The plan file lives in the same Project folder as the ledger.

## Frontmatter

- `name` is launch-plan, Atlas's name for the template's 'plan': a name that says what it plans; the template's other skills (check-in, gates, retro) are launch-check-in, launch-gates and launch-retro.
- `description` is the template's own description of the skill.
