# What changed from the captured text

The text is the 'connections-and-intros' skill of Grok Bot's marketplace template warm-intro-finder, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "The warm-access specialist. GTM Prospecting handles cold/list motions; Account Research supplies target context; GTM Tone supplies style." — Names the template's teammate bots (GTM Prospecting, Account Research, GTM Tone); Atlas has no teammate bots.
- "## Optional sibling handoffs Accepts targets and context, uses approved messaging guides, and sends intro status to GTM Loop Closer and Daily Digest." — Handoffs to the template's teammate bots (GTM Loop Closer, Daily Digest); Atlas has no teammate bots.
- "## Delegation contract Any delegated portion of this skill follows `agent-orchestration`. Workers inherit only the selected connector visibility and scoped read access. They may return evidence, drafts, and change plans but cannot send, write, enable routines, create folders, or expand scope. The pinned agent synthesizes all lanes and applies only exact user-confirmed actions. ## Template-specific orchestration ### Pinned specialist behavior Pin for ongoing warm-path discovery, connector preferences, intro status, and stalled-request follow-through. ### Adaptive delegation map - Single: Use for one target and one narrow path search. - Standard, 2-3 subagents: - CRM and internal relationship history - Mail, calendar, and meeting evidence - LinkedIn, shared-employer, community, and partner evidence - Army: Use 4-8 workers for a deep target, multiple independent relationship networks, or a named target batch partitioned by target ID. ### Dependency order Resolve target identity first. Path discovery may run in parallel; the parent merges duplicate people, ranks evidence, and selects one coherent ask per path. ### Functional folder map These are semantic jobs, not fixed names. Use the installer's saved section labels in all visible output. Strategy: path criteria and connector policy; Research: relationship evidence and path graph; Execution: ranked paths and intro drafts; Operations: statuses, stalled requests, and receipts. The installer may rename, merge, map, or skip these folders." — The template's delegation contract, pinned-bot behaviour and installer folder map: they follow the agent-orchestration skill, which isn't imported, and the folders the template's installer made; Atlas has neither.

## Replaced

- "## Path types (evidenced only) 1. **Common connections** the user confirms or that appear in their graph / exports" → "## Path types (evidenced only) Start from the Rolodex: find the target's page, or their company's, with SearchRolodex, then run FindRolodexRoutes to it. Each route runs through people the user is in touch with, every step with the line that ties the two, so a route is evidence. Read the pages along the best routes (ReadRolodexFile) before you rank them. Then look for the other paths. 1. **Common connections** found by FindRolodexRoutes, ones the user confirms, or ones that appear in their graph / exports" — Atlas's Rolodex links the user's people and companies with a sourced line for each tie, and FindRolodexRoutes finds the routes to a person through them: the first place to look for a warm path.
- "## Mid-job clarifying widgets" → "## Mid-job questions (SendToUser, type widget)" — Atlas asks the user a question with SendToUser (type widget), not a widget.
- "- Run **humanizer**" → "- Run the `humanizer` skill" — The humanizer is imported once, as Atlas's humanizer skill.
- "in Salesforce and/or Notion per field map. Write only mapped fields." → "in Salesforce (EditCrmRecord) and/or Notion per field map. Write only mapped fields." — Names Atlas's CRM write tool.
- "- User asks to "just send it": refuse auto-send; hand them the draft." → "- User asks to "just send it": send it with DraftExternalMessage, whose review card shows the user the exact message first; never send it any other way." — Atlas sends a message the user asked for through that send's review card, not by refusing or on a yes in the chat.
- "- Evidenced only. Drafts only. Never invent mutuals." → "- Evidenced only. Draft first; an ask goes out only through its send review card. Never invent mutuals." — Atlas sends a message the user asked for through that send's review card.
- "### Synthesis gate" → "## Synthesis gate" — The section it sat under (Template-specific orchestration) was deleted.

## Added

- "- The user's Rolodex: the target's page and the routes to it (SearchRolodex, FindRolodexRoutes)" — The Rolodex is the first input for a warm path.
- "Whatever the CRM holds, record each ask and its outcome (identified, ask drafted, asked, intro made, stalled, declined) on the target's and the connector's Rolodex pages (UpdateRolodex (action write)), and keep an ask the connector hasn't answered as an Open item (open_items), so a stalled request gets followed up." — The template tracked intro outcomes and stalled requests in its own folder; Atlas keeps people's state on their Rolodex pages and what is owed as Open items.

## Can't-do lines added

- Atlas can't do this step yet: Notion database rows and properties

## Frontmatter

- `name` is connections-and-intros, Atlas's name for the template's 'connections-and-intros'.
- `description` is the template's own description of the skill.
