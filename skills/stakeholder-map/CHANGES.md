# What changed from the captured text

The text is the 'Stakeholder map' skill of Grok Bot's marketplace template account-book, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "1. Start from the names the user already has. Someone in their notes matters more than anyone you find cold." → "1. Start from the names the user already has: their notes, and the company's Rolodex page and the pages of its people (SearchRolodex, ReadRolodexFile). Someone in their notes or their Rolodex matters more than anyone you find cold." — Atlas keeps the people the user works with in the Rolodex, the first place to look for names at an account.
- "and one warm path in when a public connection exists." → "and one warm path in when a public connection exists or FindRolodexRoutes finds one through the people the user is in touch with." — FindRolodexRoutes finds routes to a person or company through the user's Rolodex links.

## Added

- "The account file is `accounts/<company>.md` in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its account files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a file that lasts lives in a Project.

## Frontmatter

- `name` is stakeholder-map, Atlas's name for the template's 'Stakeholder map', in kebab-case.
- `description` is the template's own description of the skill.

## Description

- `description` rewritten in Grok Bot's built-in pattern (the moment, what it comes before, the neighbouring skill by name): it now says it covers one account and contact-ranking a batch, the developer's decision (2026-11-04, .scratch/verification-2026-11-03/phase-d/decisions.md; issue 64).
