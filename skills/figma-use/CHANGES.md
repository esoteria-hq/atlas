# What changed from the captured text

The text is Figma's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- Links between this package's files that were written relative to the linking file became the package-relative path Skill's file_path takes (mapping table: the package's own files).
- Each link to another of the plugin's skills, `[<text>](../<skill>/SKILL.md)` or a file in it, became "the `<Atlas name>` skill" or "<file> in the `<Atlas name>` skill", a section it pointed at kept as `#<anchor>` (spec, Copying rules: a link to another imported skill is rewritten to its Atlas name).
- "- [references/working-with-design-systems/](references/working-with-design-systems/)" became "- [working-with-design-systems/](references/working-with-design-systems/wwds.md)": the link named a folder, which Skill can't open, so it now opens the folder's entry file, wwds.md, the one SKILL.md says to start with; its label drops "references/", which the import check would read as a file of its own.
- The links to references/plugin-api-standalone.d.ts are marked (missing): the 491,064-byte Plugin API typings stay out of the package, since Atlas's skill security scan refuses any instruction or helper file over 65,536 characters and would block the whole package (atlas/skills/security.py, MAX_SCAN_CHARS). SOURCE.json records the file under `not_copied` with its sha256 and the public address its first line names. Two of the links in SKILL.md were labelled with the path, "[references/plugin-api-standalone.d.ts]"; they are labelled "[plugin-api-standalone.d.ts]", since the import check reads a path in a label as a file link of its own.

## Can't-do lines added

- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools
- Atlas can't do this step yet: Figma's own MCP tools (in references/api-reference.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/common-patterns.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/component-patterns.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/critical-rules-deep.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/effect-style-patterns.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/fig-builder.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/gotchas.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/plugin-api-patterns.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/plugin-api-standalone.index.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/text-style-patterns.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/validation-and-recovery.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/variable-patterns.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/working-with-design-systems/wwds-components--using.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/working-with-design-systems/wwds-effect-styles.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/working-with-design-systems/wwds-text-styles.md)
- Atlas can't do this step yet: Figma's own MCP tools (in references/working-with-design-systems/wwds-variables--using.md)

## Frontmatter

- `name` is the plugin's own, figma-use, which already starts with the app's name.
- `disable-model-invocation` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Atlas lists a connector skill while its connector is connected (atlas/tools/skill_guides.py) and the model loads it with Skill.
