# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- ", then `RecallMemory` for older facts (a dietary rule, places they loved or refused, a usual price range)" — False about Atlas: Atlas's memory has no search; every saved entry is already in the Memory section of the prompt.

## Renamed beyond single names

- "ask for the neighborhood with a question widget (allowCustom)." became "ask for the neighborhood with SendToUser (type widget), which takes their own words.". Grok's question widget is Atlas's SendToUser (type widget). Grok's allowCustom is SendToUser (type widget)'s own-words answer: a choice also accepts the user's own words.
- "ask one high-value question with a question widget, never several generic ones." became "ask one high-value question with SendToUser (type widget), never several generic ones.". Grok's question widget is Atlas's SendToUser (type widget).

## Can't-do lines added

None.

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
## Replaced

- "(the menu, a map of the shortlist), at its exact saved path." → "(the menu, a map of the shortlist), on a MEDIA: line." — A picture reaches the user's reply on a MEDIA: line (prompt rule).
