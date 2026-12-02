# What changed from the captured text

The text is the 'Daily X brief' skill of Grok Bot's marketplace template x-brief, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "1. Read the watch list and the seen log first." → "1. Read the watch list and the seen log first (`x-brief/watch-list.md` and `x-brief/seen-log.md` in the Project selected for this work, project_list; with no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for them)." — Grok's bot kept its working files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.
- "2. Fetch every account and search across the window, posting what you have read as you go so the user sees movement inside a minute." → "2. Fetch every account (ListXUserPosts) and search (SearchX) across the window." — Names Atlas's X tools; Atlas replies once at the end of a turn, so it doesn't post progress as it reads.
- "Fallbacks: when X is connected, read through it," → "Fallbacks: when X is connected, read through it (ListXUserPosts, SearchX, ReadXThread)," — Names Atlas's X tools.
- "Save the brief dated under x-brief and attach it here, then deliver it to the destination they picked. Anything that posts or sends goes to them as a draft first." → "Save the brief dated under `x-brief/` in the Project and attach it here, then deliver it where they asked for it. Anything that posts or sends goes on Atlas's card for that send first." — Grok's bot kept its working files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project. Atlas sends on the user's request through the card for that send (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on the template's own rule.

## Frontmatter

- `name` is daily-x-brief, Atlas's name for the template's 'Daily X brief', in kebab-case.
- `description` was rewritten: The template's routine doesn't come with the skill; the user sets one up by asking.
