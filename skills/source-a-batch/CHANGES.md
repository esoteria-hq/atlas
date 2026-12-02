# What changed from the captured text

The text is the 'Source a batch' skill of Grok Bot's marketplace template sherlock, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "run Lookalike search instead of a cold pattern search." → "load the `lookalike-search` skill instead of a cold pattern search." — Names the skill by its Atlas name.

## Added

- "The search folder is a folder, `search/`, in the Project selected for this work (project_list), holding the scorecard, the shortlist and the pipeline list. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its search folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a search folder that lasts lives in a Project.

## Can't-do lines added

- Atlas can't do this step yet: messages during a turn

## Frontmatter

- `name` is source-a-batch, Atlas's name for the template's 'Source a batch', in kebab-case.
- `description` was rewritten: the template's ("Use when the user asks for candidates, ...") didn't say candidates for a job, so a model asked for engineers to reach out to loaded prospecting, Atlas's sales skill, instead (template ticket 13's live run).
