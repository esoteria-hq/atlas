# What changed from the captured text

The text is Stripe's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "[appearance options API](/connect/embedded-appearance-options)" became "[appearance options API](https://docs.stripe.com/connect/embedded-appearance-options)": the plugin's site-relative Stripe docs link, written as the full docs address it points at.
- In references/recommendation-template.md, the `connect-build` skill is marked (missing): the capture doesn't hold it.
- In references/company-researcher.md: "`WebFetch` the homepage." became "Fetch the homepage with `WebFetch`.". WebFetch stays WebFetch, Atlas's tool of the same name; the sentence keeps its verb.
- In references/terminology-rules.md: "This plugin is a public artifact." became "This connector skill is a public artifact." (mapping table: this plugin → the connector and its connector skills).
- AskUserQuestion became SendToUser (type widget), Grep and Glob became SearchFiles (mapping table), and WebSearch and WebFetch stay as captured, Atlas's tools of the same names, in SKILL.md, references/discovery-questions.md and references/company-researcher.md.

## Frontmatter

- `name` is stripe-connect-recommend, Atlas's name for the plugin's connect-recommend: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
