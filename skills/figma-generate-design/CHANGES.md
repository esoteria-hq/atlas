# What changed from the captured text

The text is Figma's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- Each link to another of the plugin's skills, `[<text>](../<skill>/SKILL.md)` or a file in it, became "the `<Atlas name>` skill" or "<file> in the `<Atlas name>` skill", a section it pointed at kept as `#<anchor>` (spec, Copying rules: a link to another imported skill is rewritten to its Atlas name).

## Can't-do lines added

- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools

## Frontmatter

- `name` is the plugin's own, figma-generate-design, which already starts with the app's name.
- `disable-model-invocation` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Atlas lists a connector skill while its connector is connected (atlas/tools/skill_guides.py) and the model loads it with Skill.
