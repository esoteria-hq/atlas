# What changed from the captured text

The text is Apollo's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "`mcp__claude_ai_Apollo_MCP__apollo_<tool>`" became "`apollo_<tool>` through RunAppAction" (each time). The plugin host qualifies Apollo's MCP tool names; Atlas calls the connected Apollo server's tools by their own names with RunAppAction (mapping table: mcp__; the using-apollo skill).
- "`/apollo:sequence-load <request>`" became "`apollo-sequence-load: <request>`" (each example). Grok runs a plugin skill as a slash command; Atlas loads it by its Atlas name with Skill (mapping table: /<plugin>:<skill>).
- "provides targeting criteria and a sequence name via "$ARGUMENTS"." became "provides targeting criteria and a sequence name via their request.". Grok passes a plugin skill the text it was invoked with as $ARGUMENTS; Skill loads a skill without arguments, so the request names it (mapping table: $ARGUMENTS).
- "From "$ARGUMENTS", extract" became "From the request, extract". As above (mapping table: $ARGUMENTS).

## Frontmatter

- `name` is apollo-sequence-load, Atlas's name for the plugin's sequence-load: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `user-invocable`, `argument-hint` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`.
