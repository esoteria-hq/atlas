# What changed from the captured text

The text is Stripe's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "invoke using the Skill tool with name `stripe-projects-cli`" became "invoke using Skill with name `stripe-projects-cli`" (mapping table: the Skill tool → Skill); the `stripe-projects-cli` skill, which `stripe projects init` installs, is marked (missing) as the capture doesn't hold it.

## Can't-do lines added


## Frontmatter

- `name` is the plugin's own, stripe-projects, which already starts with the app's name.
- `allowed-tools` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Atlas offers its own tools to a run; a skill doesn't widen them.
