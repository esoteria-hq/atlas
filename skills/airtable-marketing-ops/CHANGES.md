# What changed from the captured text

The text is Airtable's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "`show-airtable-link`" became "`airtable-show-airtable-link`". A sibling skill is named by its Atlas name, `<app>-<skill>` (3 times, in SKILL.md and its references).
- "`agent-activity-log`" became "`airtable-agent-activity-log`". A sibling skill is named by its Atlas name, `<app>-<skill>` (once, in SKILL.md and its references).
- "`product-ops`" became "`airtable-product-ops`". A sibling skill is named by its Atlas name, `<app>-<skill>` (once, in references/migrations.md).
- "The installer audience for this plugin is AI-forward" became "The installer audience for this connector is AI-forward". A Grok plugin is Atlas's connector with its connector skills (mapping table: this plugin). In SKILL.md and references/build-shapes.md.
- "those teams are this plugin's installer audience by selection." became "those teams are this connector's installer audience by selection.". A Grok plugin is Atlas's connector with its connector skills (mapping table: this plugin). In references/migrations.md.
- "as the bot posts each captured request" became "as the Slack bot posts each captured request". references/build-shapes.md: "the bot" is the mapping table's name for Grok; this bot is the Slack bot of the pattern above, so it is named as one.
- "-   Notion MCP server (official Notion MCP exists; verify current capabilities)." became "-   Atlas's Notion tools (the using-notion skill; verify current capabilities).". references/migrations.md: Notion's own MCP server is Atlas's Notion tools (mapping table: Notion MCP).
- The short word for a sales representative, the vendor's word for a team's salespeople, became "Field Agents", "Field agents", "Field-agent", "field agent", "field-agent", "salespeople", "seller" (9 times). Atlas's words call the person Atlas works for the user and never use that short word (tests/harness/test_the_user_in_model_words.py); here it means a team's salespeople, so it becomes the plain word for the role.

## Can't-do lines added


## Frontmatter

- `name` is airtable-marketing-ops, Atlas's name for the plugin's marketing-ops: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `license`, `metadata` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`; the licence (`license: MIT`) is recorded in SOURCE.json.
