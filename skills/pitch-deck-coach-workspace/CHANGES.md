# What changed from the captured text

The text is the 'pdc-workspace' skill of Grok Bot's marketplace template pitch-deck-coach, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: pdc-workspace description: >- Use with pitch-deck-coach for the Deck Model schema, Review Workspace artifacts, revision OS, and output contracts. ---" — The skill's own frontmatter inside the captured text; the package's frontmatter replaces it.

## Replaced

- "Delivery is separate from creation. If a channel cannot attach files, preserve the existing workspace and tell the founder to open the 1:1 and say DELIVER <review_id>. Do not regenerate." → "Delivery is separate from creation: publish the workspace's files with PublishFile so the founder can open them. Do not regenerate." — Atlas has one chat that shows a published file itself; there are no channel surfaces without attachments and no 1:1 to hand delivery to.

## Added

- "Write the Review Workspace in the Project selected for this work (project_list), so a later revision finds its Deck Model and stable IDs. With no Project selected, write it in this task's folder and tell the founder it won't carry into another chat until they select a Project for it. Publish its files with PublishFile so the founder can open them." — Grok's bot kept the workspace in its own folder across conversations; an Atlas task's folder is its own, so a workspace a revision builds on lives in a Project, and a file reaches the founder once PublishFile publishes it.

## Frontmatter

- `name` is pitch-deck-coach-workspace, Atlas's name for the template's 'pdc-workspace': the template's pdc- prefix spelled out, so the name says which skill it goes with.
- `description` is the template's own description of the skill.
