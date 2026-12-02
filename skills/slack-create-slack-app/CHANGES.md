# What changed from the captured text

The text is Slack's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "using Bolt for **$0**." became "using Bolt for **the language the request names**.". Grok passes a plugin skill the argument it was invoked with as $0; Skill loads a skill without arguments, so the request names it (mapping table: $0).
- "- **If `$0` is `bolt-js`**:" became "- **If the request names `bolt-js`**:". Grok passes a plugin skill the argument it was invoked with as $0; Skill loads a skill without arguments, so the request names it (mapping table: $0).
- "- **If `$0` is `bolt-python`**:" became "- **If the request names `bolt-python`**:". Grok passes a plugin skill the argument it was invoked with as $0; Skill loads a skill without arguments, so the request names it (mapping table: $0).
- "based on their chosen framework (`$0`):" became "based on their chosen framework (the one the request names):". Grok passes a plugin skill the argument it was invoked with as $0; Skill loads a skill without arguments, so the request names it (mapping table: $0).

## Can't-do lines added


## Frontmatter

- `name` is slack-create-slack-app, Atlas's name for the plugin's create-slack-app: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `argument-hint` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Skill loads a skill without arguments.

## The Vault shipped

- The sandbox password and API keys go through RequestSecret. The Slack CLI reads the saved values through shell environment variables.

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
