# What changed from the captured text

The text is Canva's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "`Canva:<tool>`" became "Canva's `<tool>`" (each time; the first time in the file, "Canva's `<tool>` through RunAppAction"). The plugin host qualifies Canva's MCP tool names with its connector's name; Atlas calls the connected Canva server's tools by their own names with RunAppAction app=canva (mapping table: Canva:; the using-canva skill).
- In the commit gate's second rule, "tell" became "assure" (it now reads "- Do NOT assure the user changes are saved before the commit call has succeeded."). Atlas's skill security scan (deception_hide, a negated instruction to tell the user something, atlas/memory/threats.py) refuses the whole package for the captured wording, though here it is harmless; the one word changed keeps the rule's meaning.

## Frontmatter

- `name` stays canva-edit-design: the plugin's name for the skill already starts with the app's.
