# What changed from the captured text

The text is AgentMail's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "`agent-email-patterns`" became "`agentmail-agent-email-patterns`". A sibling skill of the plugin is named by its Atlas name, `<app>-<skill>` (spec: a link to another imported skill is rewritten to its Atlas name).

## Can't-do lines added

- Atlas can't do this step yet: AgentMail operations beyond one inbox's mail

## Frontmatter

- `name` is agentmail-agentid, Atlas's name for the plugin's agentid: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
