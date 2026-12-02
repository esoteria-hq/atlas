# What changed from the captured text

The text is the 'check-in' skill of Grok Bot's marketplace template marketing-project-manager, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "The scheduled status routine, and any time the user asks where things stand." → "A status routine the user set up, and any time the user asks where things stand." — The template's routines don't come with its skills; the user sets one up by asking (writing-routines).
- "1. Re-read /workspace/pm/plan.md and /workspace/pm/items.md." → "1. Re-read `pm/plan.md` and `pm/items.md` in the Project selected for this work (project_list). With no Project selected, use this task's folder and tell the user the status won't carry into another chat until they select a Project for it." — Grok's bot kept the plan in its own folder; in Atlas a plan that lasts lives in a Project, the same files launch-plan writes.
- "Store under /workspace/pm/checkins/<date>/<item-id>-<slug>.png." → "Store under `pm/checkins/<date>/<item-id>-<slug>.png` beside the plan." — Check-in evidence lives in the same Project folder as the plan.
- "to the teammate that owns it or to the user otherwise," → "to the person the user named as its owner (a message to them goes on that send's card) or to the user otherwise," — Grok's bot chased teammate bots; Atlas has none, and a message to another person goes out only on its card.

## Frontmatter

- `name` is launch-check-in, Atlas's name for the template's 'check-in': a name that says what it checks in on, beside launch-plan, launch-gates and launch-retro.
- `description` was rewritten: The template's routine doesn't come with the skill (the user sets one up by asking), and the words launch and campaign let Skill find it outside its bot.
