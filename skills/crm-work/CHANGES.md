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

## Merged: account-research's `account-sot-sync`

Its apply gate, write rules, conflict and schema-drift rules and fallbacks come in as the section "A system of record outside the CRM".

## Added

- "Some users keep their accounts in a Notion database, a Google Sheet, a pasted table or a CSV file, instead of a CRM or beside one." — the four targets of its "SoT target?" choice
- "The first time, ask which one and how its columns map to the research fields. Keep the field map in the Project selected for this work (project_list); with no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Setup; the bot kept the field map in its own memory, and a file that lasts across chats lives in a Project
- "Before a write, show the destination, the canonical row, each field with its old value where there is one and its new value, and the source of each new value. Write what the user asked for; research alone writes nothing." — Apply gate; under Atlas's requests-authorize-ordinary-work decision the user's request is the go-ahead, so the gate shows the change rather than asking for a yes
- "Update only mapped fields. Append to a notes field with the date and source, and never overwrite history." — Write rules
- "Two sources that disagree: flag both for the user rather than choosing." — Write rules
- "Never invent a value to fill a required field; leave it blank or Unknown." — Write rules
- "Columns renamed since the map was made: read the columns again before writing, and ask about the change." — Edge cases: schema drift
- "Partial research: write only the finished parts and mark the rest pending." — Edge cases
- "Two rows for one account: ask which is canonical before merging them." — Edge cases
- "A Google Sheet is read and written through `SearchGoogleMethods` and `RunGoogleMethod`. Writing a Notion database's rows and properties:" — names Atlas's Google tools; Atlas's Notion tools don't write database rows, so that step has its can't-do line
- "Atlas can't do this step yet: Notion database rows and properties" — Atlas's Notion tools create, append to and edit pages, not database rows
- "With no destination connected, return a paste-ready Markdown table or a CSV file with the same columns, or keep the findings in chat until the user connects one." — Fallbacks
- "Report a receipt: the fields touched, the rows created or updated, and the conflicts flagged." — Output

## Not taken

- "Prepare system-of-record changes from account research, then let the pinned agent apply only the exact user-confirmed fields." — the pinned agent is the bot
- "The pinned agent applies only the exact confirmed change. A subagent never writes." — the bot and its workers
- ""Change-plan mode?" options: "Draft append-notes change" / "Draft mapped-field changes + notes" / "Dry run only"" — clarifying widgets; Atlas asks with SendToUser (type widget) when a choice is missing
- "Drafts/status only in Slack." — Atlas's DraftExternalMessage card covers a Slack post
- "Their artifact is SoT; never ship a creator file." — about the template's own files
- "Any delegated portion of this skill follows `agent-orchestration`." — teammate bots and their delegation contract; Atlas has none

## Merged: sequencer's `crm-adapter`

Its cases for no CRM, a CRM without a connection, a CSV export and a CRM that goes away mid-run come in as the section "No CRM, or a CRM read another way". Discovering real field and stage names is this skill's step 1 already.

## Added

- "No CRM: the user's tracker (a sheet or a prospect list) is the record. Ownership and pause rules become rules the user states once, and you say plainly which guard can't run, such as pausing outreach on an open deal." — The four cases, case 4
- "A CRM with no connection: the user signs in with Take over (`RequestTakeOver`), and you read the views and records they point you at. Every number says which view it came from and when." — case 2; the sign-in goes to the user with Take over
- "A CSV export: check its columns before using it, and put the export date on every number that comes from it." — case 3
- "A CRM that becomes unavailable mid-run: say so in one line, fall back to the tracker's rules, name the guard that is off, and keep going." — When the CRM is unavailable
- "Keep the discovered field names (pause stage, owner field, activity field) as a short mapping, never copies of the records." — Discover, do not assume; and its Never: "Save mappings and ids, not contents"

## Not taken

- "Save the discovered names in `/workspace/sequencer/state.md` as a short mapping: pause stage, owner field, activity field." — the template's own bot and its folders, which Atlas lacks
- "A write happens only when the user says yes to that specific write in that conversation" — Atlas's requested record edits run within checked scope (docs/adr/2026-10-15-requests-authorize-ordinary-work.md)
- "Never create, update, or delete a record from a routine." — a routine the user set up runs with chat's tools and its CheckCampaignMailbox records CRM activity, as this skill already says
- "The user signs in inside my browser through connect-accounts" — connect-accounts is the template's skill; Atlas hands the sign-in over with Take over

## Replaced

- "Read and update requested records, log campaign activity and inspect hygiene." → "When the user asks to look up, add, change or log something in their CRM, or the sheet or Notion table they track accounts in: move a stage, log a call or email, add a contact, check records are clean ('mark Acme closed-won', 'log today's call'), read this before you write. Judging a deal is deal-management." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).
