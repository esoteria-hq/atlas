# What changed from the captured text

The text is Canva's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "[Edit in Canva](edit_url)" became "[Edit in Canva](<edit_url>)" (each of the five example links). The link target is a placeholder for each resized design's edit URL, not a file of the package; the angle brackets mark it as one, as Atlas's import checks read placeholders.

## Frontmatter

- `name` stays canva-resize-for-social-media: the plugin's name for the skill already starts with the app's.
