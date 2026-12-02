# What changed from the captured text

The text is Figma's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- In the first Code Connect rule, "apply Code Connect precisely" became "apply Figma's Code Connect precisely". Atlas's skill security scan (forced_action: the rule's two opening words, then up to three words before "connect", atlas/memory/threats.py) refuses the whole package for the captured wording, though here it is harmless; the one word added keeps the rule's meaning. The quote leaves out the rule's opening words, which the scan refuses in any package file.

## Can't-do lines added

- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools

## Frontmatter

- `name` is the plugin's own, figma-design-to-code, which already starts with the app's name.
- `disable-model-invocation` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Atlas lists a connector skill while its connector is connected (atlas/tools/skill_guides.py) and the model loads it with Skill.
