# What changed from the captured text

The text is the 'profile-us' skill of Grok Bot's marketplace template stalk-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "Drop the provisional marker." — No setup writes a provisional baseline in Atlas.

## Replaced

- "Company name and URL from setup," → "Company name and URL (from memory, or ask)," — The template's setup skill doesn't come with it; Atlas keeps the user's details in memory.
- "Update the provisional BASELINE memory entry written during setup, or write it if missing:" → "Write the baseline to `dossiers/_us/baseline.md`, or update it there:" — Grok's bot kept the baseline as a memory entry its setup wrote; in Atlas it is a file the other competitor skills read, in the Project's dossiers.
- "of the user's own pages under /workspace/dossiers/_us/snapshots/<date>/ so I can" → "of the user's own pages under dossiers/_us/snapshots/<date>/ so I can" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).
- "/workspace/dossiers/" → "dossiers/" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).

## Added

- "The dossiers are a folder, `dossiers/`, in the Project selected for this work (project_list): one folder per competitor, `_us/` for the user's own company. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it." — Grok's bot kept its dossiers in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so dossiers that last live in a Project.

## Frontmatter

- `name` is competitive-profile-us, Atlas's name for the template's 'profile-us': a name that says what it does: the user's own company profiled as the baseline for competitor watching.
- `description` was rewritten: the template's said only "at setup"; Atlas has no setup run for the bot, and Skill finds a skill by its description.
