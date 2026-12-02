# What changed from the captured text

The text is the 'review-sheet' skill of Grok Bot's marketplace template performance-marketer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "the copy source (a paste, a document in Drive, or a teammate handoff)" → "the copy source (a paste, a document in Drive, or a colleague's brief)" — A teammate handoff was copy passed over from the template's sibling bots; Atlas has no teammate bots, but a colleague may hand the user copy.
- "same sheet is written as Markdown in chat and saved to /workspace/ads/<platform>/<campaign-slug>/review-sheet.md." → "same sheet is written as Markdown in chat and saved as `ads/<platform>/<campaign-slug>/review-sheet.md` in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a file that lasts lives in a Project.
- "the paste, the document, the teammate handoff, or" → "the paste, the document, the colleague's brief, or" — As for the inputs: Atlas has no teammate bots.

## Frontmatter

- `name` is ad-review-sheet, Atlas's name for the template's 'review-sheet': a name that says it is the review sheet for a paid ad campaign; review-sheet alone doesn't say what is reviewed.
- `description` was rewritten: the template's said only "a sheet"; naming paid ads and ad copy lets Skill find it for an ad request.
