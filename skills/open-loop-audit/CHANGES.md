# What changed from the captured text

The text is the 'open-loop-audit' skill of Grok Bot's marketplace template follow-through-agent, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "## Delegation contract Any delegated portion of this skill follows `agent-orchestration`. Workers inherit only the selected connector visibility and scoped read access. They may return evidence, drafts, and change plans but cannot send, write, enable routines, create folders, or expand scope. The pinned agent synthesizes all lanes and applies only exact user-confirmed actions. ## Template-specific orchestration ### Pinned specialist behavior Pin for continuous cross-system commitment reconciliation and ownership of the open-loop queue. ### Adaptive delegation map - Single: Use for one meeting, thread, commitment, or customer fact. - Standard, 2-3 subagents: - Meetings and explicit commitments - Inbox and Slack asks or promised follow-ups - CRM, task, calendar, and workspace completion evidence - Army: Use 4-8 workers only for named teams, account groups, or time windows partitioned without overlapping loops. ### Dependency order Normalize people, accounts, dates, and destination systems before synthesis. The parent deduplicates the same loop across sources and owns closure state. ### Functional folder map These are semantic jobs, not fixed names. Use the installer's saved section labels in all visible output. Strategy: follow-through policy and ownership rules; Research: commitment evidence; Execution: loop queue and closure drafts; Operations: statuses, destinations, and receipts. The installer may rename, merge, map, or skip these folders." — The template's delegation contract, pinned-bot behaviour and installer folder map: they follow the agent-orchestration skill, which isn't imported, and the folders the template's installer made; Atlas has neither.

## Replaced

- "3. Reconcile against CRM activity, tasks, sent mail, calendar, and workspace records." → "3. Reconcile against CRM activity, tasks, sent mail, calendar, and workspace records, the user's Open items (open_items) and the owes lines on their people's Rolodex pages (ReadRolodexFile)." — Atlas already tracks what the user owes and is owed as Open items and on Rolodex pages; a loop recorded there isn't a new one.
- "### Synthesis gate" → "## Synthesis gate" — The section it sat under (Template-specific orchestration) was deleted.

## Added

- "7. Keep each Open, Waiting or Blocked loop as an Open item (open_items), updating the one already there rather than adding another, so it stays tracked until it closes." — The template kept its open-loop queue in its own folder; Atlas tracks work owed and waited on as Open items.

## Frontmatter

- `name` is open-loop-audit, Atlas's name for the template's 'open-loop-audit'.
- `description` was rewritten: the template's ("Find explicit commitments and information that lack a completed destination or owner.") didn't say open loop or where it looks; Skill finds a skill by its description.
