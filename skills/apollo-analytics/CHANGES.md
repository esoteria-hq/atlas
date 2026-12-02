# What changed from the captured text

The text is Apollo's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "`mcp__claude_ai_Apollo_MCP__apollo_<tool>`" became "`apollo_<tool>` through RunAppAction" (each time). The plugin host qualifies Apollo's MCP tool names; Atlas calls the connected Apollo server's tools by their own names with RunAppAction (mapping table: mcp__; the using-apollo skill).
- "`/apollo:analytics <request>`" became "`apollo-analytics: <request>`" (each example). Grok runs a plugin skill as a slash command; Atlas loads it by its Atlas name with Skill (mapping table: /<plugin>:<skill>).
- "asks a question via "$ARGUMENTS"." became "asks a question via their request.". Grok passes a plugin skill the text it was invoked with as $ARGUMENTS; Skill loads a skill without arguments, so the request names it (mapping table: $ARGUMENTS).
- "Parse "$ARGUMENTS" to determine" became "Parse the request to determine". As above (mapping table: $ARGUMENTS).
- The short word for a sales representative, the vendor's word for a team's salespeople, became "seller", "sellers" (8 times). Atlas's words call the person Atlas works for the user and never use that short word (tests/harness/test_the_user_in_model_words.py); here it means a team's salespeople, so it becomes the plain word for the role.

## Frontmatter

- `name` is apollo-analytics, Atlas's name for the plugin's analytics: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `user-invocable`, `argument-hint` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`.
