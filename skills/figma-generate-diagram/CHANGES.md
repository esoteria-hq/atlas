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
- Atlas can't do this step yet: Figma's own MCP tools (in references/architecture.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/erd.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/flowchart.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/gantt.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/sequence.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/state.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/workflow.md)

## Frontmatter

- `name` is the plugin's own, figma-generate-diagram, which already starts with the app's name.
