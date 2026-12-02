# What changed from the captured text

The text is Slack's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "If `$0` is provided, it is either" became "If the request names one, it is either". Grok passes a plugin skill the argument it was invoked with as $0; Skill loads a skill without arguments, so the request names it (mapping table: $0).
- "WebFetch this URL, with the query" became "Fetch this URL with WebFetch, with the query". Grok's WebFetch is Atlas's WebFetch (mapping table); the sentence keeps its verb.
- "- WebFetch `https://docs.slack.dev/llms-sitemap.md`," became "- Fetch `https://docs.slack.dev/llms-sitemap.md` with WebFetch,". Grok's WebFetch is Atlas's WebFetch (mapping table); the sentence keeps its verb.
- "2. **WebFetch** it." became "2. Fetch it with **WebFetch**.". Grok's WebFetch is Atlas's WebFetch (mapping table); the sentence keeps its verb.

## Frontmatter

- `name` is the plugin's own, slack-docs, which already starts with the app's name.
- `argument-hint` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Skill loads a skill without arguments.
