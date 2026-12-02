# What changed from the captured text

The text is Slack's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "If `$0` is provided, it is either" became "If the request names one, it is either". Grok passes a plugin skill the argument it was invoked with as $0; Skill loads a skill without arguments, so the request names it (mapping table: $0).
- "WebFetch the live method index:" became "Fetch the live method index with WebFetch:". Grok's WebFetch is Atlas's WebFetch (mapping table); the sentence keeps its verb.
- "Without the CLI, WebFetch the index" became "Without the CLI, fetch the index with WebFetch". Grok's WebFetch is Atlas's WebFetch (mapping table); the sentence keeps its verb.

## Can't-do lines added


## Frontmatter

- `name` is the plugin's own, slack-api, which already starts with the app's name.
- `argument-hint` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Skill loads a skill without arguments.

## The Vault shipped

- When this skill was first imported, a step that kept a secret on the computer carried "Atlas can't do this step yet: the password vault". The Vault has shipped, but it holds only website logins and contact details, filled into web pages, so those steps carry the capability they really need instead: vendor tokens on the cloud computer, whose can't-do line already stood above the same step.

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
