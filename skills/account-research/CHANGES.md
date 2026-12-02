# What changed

This package is Atlas's own adaptation of the sources SOURCE.json lists. Template skills from Grok
Bot's marketplace were merged into it (`.scratch/template-skills/spec.md`, "Merges"; SOURCE.json
lists each, `merged`): their useful lines folded in, in this package's style, and the rest left out.
Every addition below is quoted with where it came from; every line left out of a merged skill is
named with why. Lines false about Atlas never came in: the template's own bot, its folders and
setup file, teammate bots and their delegation contract, its widgets, and approvals by a yes in the
conversation (Atlas's review card for a send instead).

## Deleted

Nothing was deleted. Atlas's own text is unchanged; the merges only add to it.

## Merged: account-research's `account-research`

Its research lanes, depth choice, output format, edge cases and change-plan gate come in as the section "Depth, lanes and the brief".

## Added

- "Confirm the legal entity and its domain before researching. A conglomerate or subsidiary: ask which entity is in scope. No domain: search for candidates and ask; never guess." — Process step 1, the Fallbacks' "No domain" and the Edge cases' conglomerate line
- "Fit the depth to the question. One quick pass for a fact check, one stakeholder or a narrow meeting question; two or three lanes for a standard brief; four to eight lanes for a deep named-account brief." — the Adaptive delegation map: Single, Standard and Army
- "Lanes: company and strategy (filings, news, careers themes); people and buying committee (roles only when sourced); product and technical signals (stack, integrations, sourced only); competitive and partner landscape; risk, timing and trigger events." — Candidate lanes for Standard or Army mode
- "Independent lanes can run as subagents (`Task`) that return evidence only. Entity resolution, conflicts and the synthesis stay with you. More lanes are not better research." — "What Army means" and the Dependency order; Atlas's subagents are Task
- "A lane that finds nothing reports "Nothing found", and an unsupported hypothesis stays Unknown. Two sources that conflict: show both sides for the user to judge." — the Synthesis gate and the Fallbacks' source conflict line
- "A private company with few sources: lean on careers pages, news and unknown markers, and never invent headcount." — Edge cases
- "The brief: an executive snapshot, the buying committee (sourced), initiatives and signals, relationship history, competitive notes, meeting strategy, open questions and unknowns, and a source ledger. Add lane appendices when asked." — Required extension and Output format
- "Research changes no records. To update a CRM, a Notion database or a sheet, show the exact change (destination, row, field, old value, new value, source) and write only what the user asks for, with crm-work." — Process step 5's change plan; the write itself is crm-work's

## Not taken

- "The one-account depth specialist. GTM Prospecting works across lists; Pipeline Pulse watches a portfolio; GTM Daily Digest prioritizes the day." — Scope ownership names the template's sibling bots; teammate bots and their delegation contract; Atlas has none
- "Feeds GTM Prospecting, GTM LinkedIn, GTM Connections, Deal Inspector, and GTM Daily Digest with a sourced account brief." — teammate bots and their delegation contract; Atlas has none
- ""Execution mode?" options: "Single quick pass" / "Adaptive" / "Standard 2-3 lanes" / "Army 4-8 lanes" / "Custom limits"" — clarifying widgets; Atlas asks with SendToUser (type widget) when a choice is missing
- "Synthesize into a one-pager + open questions. Run humanizer on the narrative sections." — the humanizer is its own skill; the one-pager is kept
- "then let the pinned agent write only user-confirmed mapped fields" — the pinned agent is the bot; the write is crm-work's
- "Slack updates are drafts/status, not customer-facing sends." — Atlas's DraftExternalMessage card covers a Slack post
- "Explain Strategy, Research, Execution, and Operations folder jobs; the user chooses labels and destinations." — the template's own bot and its folders, which Atlas lacks
- "Any delegated portion of this skill follows `agent-orchestration`." — teammate bots and their delegation contract; Atlas has none
- "Pin for strategic-account continuity, recurring monitoring, and a durable source ledger." — pinning a bot; Atlas has no bots

## Replaced

- "Research companies and people using appropriate depth and cited evidence." → "When the user asks who a company or person is, or wants background or a brief on an account or contact ('look into Acme before my call', 'who is their new VP?'), read this before you search. Finding new people to target is prospecting; what is new at an account researched before is account-signals-refresh." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).
