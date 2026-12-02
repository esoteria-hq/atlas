# What changed from the captured text

The text is Slack's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "If `$0` is provided, it specifies the target surface" became "If the request names one, it specifies the target surface". Grok passes a plugin skill the argument it was invoked with as $0; Skill loads a skill without arguments, so the request names it (mapping table: $0).
- "to fetch it as markdown with WebFetch (no auth required)." became "to fetch it as markdown with WebFetch (no auth required).". Grok's WebFetch is Atlas's WebFetch (mapping table); the sentence keeps its verb.
- "WebFetch it to confirm a type exists" became "Fetch it with WebFetch to confirm a type exists". Grok's WebFetch is Atlas's WebFetch (mapping table); the sentence keeps its verb.
- "1. Determine the surface from `$0` or context" became "1. Determine the surface from the request or context". Grok passes a plugin skill the argument it was invoked with as $0; Skill loads a skill without arguments, so the request names it (mapping table: $0).
- "If `$0` is provided and matches one of" became "If the request names one of". Grok passes a plugin skill the argument it was invoked with as $0; Skill loads a skill without arguments, so the request names it (mapping table: $0).
- "- WebFetch the master index" became "- Fetch the master index with WebFetch". Grok's WebFetch is Atlas's WebFetch (mapping table); the sentence keeps its verb.
- "WebFetch it before relying on any detail here:" became "Fetch it with WebFetch before relying on any detail here:". Grok's WebFetch is Atlas's WebFetch (mapping table); the sentence keeps its verb.

## Can't-do lines added


## Frontmatter

- `name` is slack-block-kit, Atlas's name for the plugin's block-kit: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `argument-hint` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Skill loads a skill without arguments.
