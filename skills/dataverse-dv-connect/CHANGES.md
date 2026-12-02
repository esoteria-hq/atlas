# What changed from the captured text

The text is Dataverse's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "dv-admin" became "dataverse-dv-admin". A sibling skill is named by its Atlas name, `<app>-<skill>`: every mention of the skill, in backticks, bold or prose and in the frontmatter description (4 times). Code that passes the name as a telemetry tag, such as get_client("dv-data") or get_plugin_headers("dv-admin", token), keeps it.
- "dv-connect" became "dataverse-dv-connect". A sibling skill is named by its Atlas name, `<app>-<skill>`: every mention of the skill, in backticks, bold or prose and in the frontmatter description (7 times). Code that passes the name as a telemetry tag, such as get_client("dv-data") or get_plugin_headers("dv-admin", token), keeps it.
- "dv-data" became "dataverse-dv-data". A sibling skill is named by its Atlas name, `<app>-<skill>`: every mention of the skill, in backticks, bold or prose and in the frontmatter description (once). Code that passes the name as a telemetry tag, such as get_client("dv-data") or get_plugin_headers("dv-admin", token), keeps it.
- "dv-metadata" became "dataverse-dv-metadata". A sibling skill is named by its Atlas name, `<app>-<skill>`: every mention of the skill, in backticks, bold or prose and in the frontmatter description (5 times). Code that passes the name as a telemetry tag, such as get_client("dv-data") or get_plugin_headers("dv-admin", token), keeps it.
- "dv-query" became "dataverse-dv-query". A sibling skill is named by its Atlas name, `<app>-<skill>`: every mention of the skill, in backticks, bold or prose and in the frontmatter description (once). Code that passes the name as a telemetry tag, such as get_client("dv-data") or get_plugin_headers("dv-admin", token), keeps it.
- "dv-solution" became "dataverse-dv-solution". A sibling skill is named by its Atlas name, `<app>-<skill>`: every mention of the skill, in backticks, bold or prose and in the frontmatter description (7 times). Code that passes the name as a telemetry tag, such as get_client("dv-data") or get_plugin_headers("dv-admin", token), keeps it.
- "scripts/auth.py" became "scripts/auth.py (missing)". The plugin's scripts/auth.py lies outside the captured skill folder (or is a file of the user's own project), so each link is kept and marked missing (6 times, in SKILL.md and references/mcp-configuration.md).
- "templates/CLAUDE.md" became "templates/CLAUDE.md (missing)". The plugin's templates/CLAUDE.md lies outside the captured skill folder (or is a file of the user's own project), so each link is kept and marked missing (once, in SKILL.md).
- "scripts/enable-mcp-client.py" became "scripts/enable-mcp-client.py (missing)". The plugin's scripts/enable-mcp-client.py lies outside the captured skill folder (or is a file of the user's own project), so each link is kept and marked missing (once, in references/mcp-configuration.md).
- "you (the agent) loaded this plugin, so you already know both values" became "you (the agent) loaded this connector's skills, so you already know both values". A Grok plugin is Atlas's connector with its connector skills (mapping table: this plugin).
- "If the user provided a URL via command parameters it is: '$ARGUMENTS'." became "If the user's request names a URL, it is that URL.". references/mcp-configuration.md: Grok passes a plugin skill the text it was invoked with as $ARGUMENTS; Skill loads a skill without arguments (rules mapping: $ARGUMENTS).

## Can't-do lines added

- Atlas can't do this step yet: adding a connector from chat

## Frontmatter

- `name` is dataverse-dv-connect, Atlas's name for the plugin's dv-connect: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
