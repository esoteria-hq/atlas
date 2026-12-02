# What changed from the captured text

The text is Glean's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- Glean's MCP tools `search`, `read_document` and `employee_search` became `RunAppAction` search, `RunAppAction` get_documents and `RunAppAction` find_people (without backticks where the captured name had none; `find_people(...)` and `get_documents "..."` inside a code span), the actions Atlas's Glean connector runs through RunAppAction (the using-glean skill; mapping table: the Glean MCP server and its tools). Glean's other MCP tools keep their names, with a can't-do line where a step needs them.
- "Requires the Glean MCP tools. If they aren't visible, ask the user to set up Glean by prompting the harness (for example, `Set up Glean for me`)." became "Requires Glean's tools. If Glean isn't connected, offer the Connect card (AskToConnect)." (mapping table: plugin connect card → the Connect card).
- "See `using-glean/reference/` for the param shape" became "See the `glean-using-glean` skill's reference/ files for the param shape": the plugin's using-glean is Atlas's glean-using-glean.
- "or `Grep`, `Read`" became "or `SearchFiles`, `Read`": the host's Grep is SearchFiles (mapping table) and its Read stays Read, Atlas's tool of the same name.
- "Offer to save it to the user's host skills directory" became "Offer to save it with UpdateSkill (action write)", and the paragraph "Skills live in the host's skills directory — e.g. `~/.claude/skills/<name>/` (personal) or `.claude/skills/<name>/` (project) for Claude Code, the equivalent location for other hosts, or `skills/<name>/` when authoring for a plugin library like this repo." became "Atlas saves a skill with UpdateSkill (action write)." (Atlas's UpdateSkill, of the same name as Grok's, saves it with action write; Atlas keeps a user's skills itself, not in a host folder).

## Can't-do lines added

- Atlas can't do this step yet: Glean's own MCP tools and agents
- Atlas can't do this step yet: Glean's own MCP tools and agents
- Atlas can't do this step yet: Glean's own MCP tools and agents
- Atlas can't do this step yet: Glean's own MCP tools and agents

## Frontmatter

- `name` is glean-skill-creation-guide, Atlas's name for the plugin's skill-creation-guide: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
