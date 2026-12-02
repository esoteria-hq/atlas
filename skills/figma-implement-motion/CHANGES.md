# What changed from the captured text

The text is Figma's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- Links between this package's files that were written relative to the linking file became the package-relative path Skill's file_path takes (mapping table: the package's own files).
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
- Atlas can't do this step yet: Figma's own MCP tools (in references/examples-and-anti-examples.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/framework-recommendations.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/motion-lint-rules.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/svg-and-path-motion.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/unsupported-and-fallbacks.md)

## Frontmatter

- `name` is the plugin's own, figma-implement-motion, which already starts with the app's name.
- `disable-model-invocation` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Atlas lists a connector skill while its connector is connected (atlas/tools/skill_guides.py) and the model loads it with Skill.
