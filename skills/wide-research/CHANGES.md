# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill", marked (missing) where Atlas doesn't bundle that skill (spec, Copying rules).

## Can't-do lines added

- Atlas can't do this step yet: helpers that start helpers (SKILL.md)
- Atlas can't do this step yet: helpers that start helpers (SKILL.md)
- Atlas can't do this step yet: helpers that start helpers (SKILL.md)

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped.
- "Today Atlas starts the helpers itself with `Task`, at most 12 a task and 3 running at once. Until a helper can start its own, assign one helper per input, or per batch when there are more inputs than that, give each the shared output schema, and merge their rows into the manager output yourself." — In SKILL.md: A task has at most 12 helpers, 3 at once, and only Atlas starts them (atlas/config.py ExecutionPolicy children_per_task and active_children; atlas/harness/delegation.py); added beside Muse's text by the developer's decision (spec, Routines and helpers).
- "Helpers have no memory, GetDynamicTools or SendToUser (type widget). They never send, spend or ask the user, and bring drafts back for you to propose with the tool that would send them." — In SKILL.md: What Task's helpers can't do (atlas/harness/delegation.py; Task's description) (audit-muse wide-research 4).

## Replaced

- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — In SKILL.md: Atlas can't set up or build a connector from the chat; an app is connected on the Connectors page (AskToConnect) and a hosted MCP server is added there under Custom MCP connections (audit-muse X1).

## Merged: account-research's `agent-orchestration`

Only the lane brief fields, the lane receipt table and the synthesis rules come in, as the section
"Lane briefs, receipts and synthesis", as decided. Muse's text is unchanged. The same text appears
in follow-through-agent, hiring-activity-monitor, pipeline-health-and-forecast, prospector and
warm-intro-finder; SOURCE.json's entry marked `merged` lists them.

## Added

- "Every helper's brief carries:" — "Every subagent receives:"; Atlas calls them helpers (`Task`).
- "- Lane name and one-sentence job" — as captured.
- "- Exact inputs and exclusions" — as captured.
- "- Required fields and output format" — as captured.
- "- Source and freshness requirements" — as captured.
- "- Stop conditions and maximum breadth" — as captured.
- "- What counts as Done, Partial, Blocked, or Nothing found" — as captured.
- "Each helper returns a compact receipt:" — "Each lane returns a compact receipt:".
- "Lane | Status | Coverage | Key findings | Unknowns/conflicts | Sources" — the receipt table, without its Draft artifact column: helpers here research.
- "When merging:" — "## Synthesis rules".
- "- Normalize entities and dates before merging." — as captured.
- "- Deduplicate repeated events, people, records, and claims across lanes." — as captured.
- "- Prefer the user's system of record; keep conflicting values visible with timestamps." — "the configured system of record": the template's saved config.
- "- A failed lane makes the result Partial, not falsely complete." — as captured.
- "- Nothing found is a valid lane result and must not be padded with guesses." — as captured.

## Not taken

- "## Terms", "## Pinning behavior", "## Folder model", "## Language and personality" and "## Routines" — Grok's pinned agents, armies, sibling templates and folder labels.
- "## Adaptive depth" and "## Delegation preflight" — this skill already says when to fan out and what each helper is given.
- "- Allowed connector scopes" and "- Draft-only and no-write boundary" — this skill already says helpers never send, spend or ask the user.
- "- The pinned agent is accountable for the final output even when workers produced it." — the pinned agent.
- "## Safety" — the helpers' limits are this skill's and Atlas's own.
