# What changed from the captured text

The text is Canva's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "`Canva:<tool>`" became "Canva's `<tool>`" (each time; the first time in the file, "Canva's `<tool>` through RunAppAction"). The plugin host qualifies Canva's MCP tool names with its connector's name; Atlas calls the connected Canva server's tools by their own names with RunAppAction app=canva (mapping table: Canva:; the using-canva skill).
- "Canva:search-brand-templates  dataset=non_empty" and "Canva:get-brand-template-dataset  template_id=<selected_id>" (call lines in code blocks) became "search-brand-templates  dataset=non_empty" and "get-brand-template-dataset  template_id=<selected_id>": the tool's own name, run through RunAppAction app=canva (mapping table: Canva:).

## Frontmatter

- `name` stays canva-bulk-create: the plugin's name for the skill already starts with the app's.
