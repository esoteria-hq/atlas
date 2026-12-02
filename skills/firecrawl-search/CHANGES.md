# What changed from the captured text

The text is Firecrawl's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- Each link to another of the plugin's skills, `[<text>](../<skill>/SKILL.md)` or a file in it, became "the `<Atlas name>` skill" or "<file> in the `<Atlas name>` skill", a section it pointed at kept as `#<anchor>` (spec, Copying rules: a link to another imported skill is rewritten to its Atlas name).
- The links to `firecrawl-cli` name it by its Atlas name, the `firecrawl` skill: firecrawl-cli is the upstream folder of this plugin's top-level CLI skill, captured as `firecrawl` (its SOURCE.json upstream).
- "Provides capabilities beyond Claude's built-in WebSearch." became "Provides capabilities beyond Atlas's built-in WebSearch.". The plugin's host assistant is Atlas here (mapping table: the bot → Atlas); WebSearch stays WebSearch, Atlas's tool of the same name.

## Can't-do lines added


## Frontmatter

- `name` is the plugin's own, firecrawl-search, which already starts with the app's name.
- `allowed-tools` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Atlas offers its own tools to a run; a skill doesn't widen them.
