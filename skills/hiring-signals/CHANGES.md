# What changed from the captured text

The text is the 'hiring-signals' skill of Grok Bot's marketplace template hiring-activity-monitor, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "The hiring-trigger specialist. Account Research provides broader depth; GTM Prospecting chooses people; Prospect CRM stores records." — Names the template's teammate bots (Account Research, GTM Prospecting, Prospect CRM); Atlas has no teammate bots.
- "## Optional sibling handoffs Writes normalized signals to Prospect CRM and sends high-fit accounts to GTM Prospecting, Account Research, and channel bots." — Handoffs to the template's teammate bots; Atlas has no teammate bots.
- "- Keep Leaders / Army (or user labels) as naming prefs for org folders." — Names the folders the template's installer made for its bots; Atlas has none.
- "## Delegation contract Any delegated portion of this skill follows `agent-orchestration`. Workers inherit only the selected connector visibility and scoped read access. They may return evidence, drafts, and change plans but cannot send, write, enable routines, create folders, or expand scope. The pinned agent synthesizes all lanes and applies only exact user-confirmed actions. ## Template-specific orchestration ### Pinned specialist behavior Pin for a standing hiring-signal feed, watch lists, source mappings, and optional digest ownership. ### Adaptive delegation map - Single: Use for one posting, one company, or one small batch. - Standard, 2-3 subagents: - Source ingestion and freshness - Normalization, dedupe, and change detection - ICP scoring, account matching, and owner handoff - Army: Use 4-8 workers for multiple independent source families, regions, job families, or named account groups. ### Dependency order Ingest and normalize before account matching. Parallel source lanes must return the shared row format; the parent deduplicates cross-source postings and prepares handoffs. ### Functional folder map These are semantic jobs, not fixed names. Use the installer's saved section labels in all visible output. Strategy: ICP and watch rules; Research: normalized signal feed and sources; Execution: account handoff briefs; Operations: mappings, cursors, dedupe, and digest receipts. The installer may rename, merge, map, or skip these folders." — The template's delegation contract, pinned-bot behaviour and installer folder map: they follow the agent-orchestration skill, which isn't imported, and the folders the template's installer made; Atlas has neither.

## Replaced

- "## Mid-job clarifying widgets (use when ambiguous)" → "## Mid-job questions (SendToUser (type widget), when ambiguous)" — Atlas asks the user a question with SendToUser (type widget), not a widget.
- "1. Configure watch list (domains, title keywords) via widgets if missing." → "1. Configure watch list (domains, title keywords) with SendToUser (type widget) if missing, and save it in memory." — Atlas asks with SendToUser (type widget) and keeps the user's settings in memory.
- "2. Ingest on a cadence (manual batch or weekday routine)." → "2. Ingest on a cadence (manual batch or a weekday routine the user sets up by asking). In a routine run, read where the last run stopped with UpdateRoutineProgress first, and record where this one stopped before it ends." — The template's routine doesn't come with the skill; a routine run keeps its cursor in UpdateRoutineProgress.
- "5. Write to Google Sheets and/or Notion." → "5. Write to Google Sheets (the using-google skill) and/or Notion. With neither, the saved feed is a file, `hiring-signals.csv`, in the Project selected for this work (project_list); with no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its saved feed in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a file that lasts lives in a Project.
- "Outside a routine, return a draft unless the user confirms the exact post." → "Outside a routine, post it with DraftExternalMessage, whose review card shows the user the exact post." — Atlas posts to Slack through DraftExternalMessage's review card, not on a yes in the chat.
- "- User wants outreach from a signal: create a structured handoff with the signal row and source, then send it to GTM Prospecting, GTM Tone, or GTM LinkedIn. Do not write outreach copy here." → "- User wants outreach from a signal: hand the signal row and its source to the `cold-outreach` skill. Do not write outreach copy here." — The template handed outreach to its teammate bots; Atlas has none, and its own outreach skill takes the signal instead (first-touch-drafts folded into cold-outreach, issue 64).
- "- Conflicting SoT: ask widget Sheets vs Notion primary." → "- Conflicting SoT: ask (SendToUser, type widget) whether Sheets or Notion is primary." — Atlas asks the user a question with SendToUser (type widget), not a widget.
- "- Run humanizer on digest blurbs and handoff briefs." → "- Run the `humanizer` skill on digest blurbs and handoff briefs." — The humanizer is imported once, as Atlas's humanizer skill.
- "If prefs missing, ask again with widgets." → "If prefs missing, ask again with SendToUser (type widget)." — Atlas asks the user a question with SendToUser (type widget), not a widget.
- "### Synthesis gate" → "## Synthesis gate" — The section it sat under (Template-specific orchestration) was deleted.

## Added

- "- Atlas's job-post lookups: the using-theirstack skill, ListPartnerCompanyJobs and FindPartnerHiringCompanies (the using-atlas-lookups skill), the using-coresignal skill, and the site-linkedin guide for LinkedIn job searches" — Names the job-post sources Atlas has, so the feed starts from them before asking the user for exports.

## Can't-do lines added

- Atlas can't do this step yet: Notion database rows and properties

## Frontmatter

- `name` is hiring-signals, Atlas's name for the template's 'hiring-signals'.
- `description` is the template's own description of the skill.
