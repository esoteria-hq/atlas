# What changed from the captured text

The text is the 'retro' skill of Grok Bot's marketplace template marketing-project-manager, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "1. Read plan.md, items.md, gates.md, and every check-in folder since the plan was written." → "1. Read `pm/plan.md`, `pm/items.md`, `pm/gates.md` and every `pm/checkins/` folder since the plan was written, in the Project selected for this work (project_list). With no Project selected, use this task's folder and tell the user the retro won't carry into another chat until they select a Project for it." — Grok's bot kept the plan in its own folder; in Atlas a plan that lasts lives in a Project, the same files launch-plan writes.
- "7. Write /workspace/pm/retro.md and build the report per html-report." → "7. Write `pm/retro.md` beside them and build the report per the html-report skill." — The retro lives in the same Project folder as the plan.

## Frontmatter

- `name` is launch-retro, Atlas's name for the template's 'retro': a name that says what it looks back on; the template's plan is launch-plan, its check-in and gates launch-check-in and launch-gates.
- `description` was rewritten: The template's description with the words a user asks for a retro in (launch, post-mortem, go/no-go), so Skill finds it outside its bot.
