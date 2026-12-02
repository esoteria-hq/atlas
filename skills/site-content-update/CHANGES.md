# What changed from the captured text

The text is the 'content-update' skill of Grok Bot's marketplace template website-ops, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "then ship per ship-a-change." → "then ship per ship-a-site-change." — Atlas's name for the template's ship-a-change.
- "A teammate that writes copy owns the full editorial pass when one exists on this team. This is the floor, not that pass." → "The full editorial pass is edit-a-draft's. This is the floor, not that pass." — Grok's bot left the full pass to a copywriting teammate bot; Atlas has none, and its full copy edit is edit-a-draft.
- "One pull request per reason, per ship-a-change," → "One pull request per reason, per ship-a-site-change," — Atlas's name for the template's ship-a-change.

## Added

- "Every change to the repo here ships through ship-a-site-change's coding job, whose prompt carries the steps below that change files. Yours are the reads (the CMS, the search and analytics platforms, the repo through the GitHub tools) and the checks on the preview." — Atlas never changes a repository itself: as Grok Bot's source-control skill says, "any change to repository contents, however small, goes through a cloud agent" (`~/code/atlas-studies/grokbot/skills/managed/source-control/SKILL.md`, line 13).

## Frontmatter

- `name` is site-content-update, Atlas's name for the template's 'content-update': a name that says whose content it updates: the user's website copy, redirects, robots rules and sitemap.
- `description` was rewritten: The template's description said "this bot"; it now names the website, so Skill finds it outside its bot.
