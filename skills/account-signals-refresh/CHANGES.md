# What changed from the captured text

The text is the 'Account signals refresh' skill of Grok Bot's marketplace template account-book, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Added

- "In a routine run, also record the check's date with UpdateRoutineProgress, which the next run reads first." — A routine run keeps what the next run needs in UpdateRoutineProgress.
- "The account files are `accounts/<company>.md` in the Project selected for this work (project_list). With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for them." — Grok's bot kept its account files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Frontmatter

- `name` is account-signals-refresh, Atlas's name for the template's 'Account signals refresh', in kebab-case.
- `description` was rewritten: the template's said "when the weekly signals routine runs"; that routine doesn't come with the skill, and the user sets one up by asking.

## Description

- `description` rewritten in Grok Bot's built-in pattern (the moment, what it comes before, the neighbouring skill by name): it now says it covers one account and signal-scan many, the developer's decision (2026-11-04, .scratch/verification-2026-11-03/phase-d/decisions.md; issue 64).
