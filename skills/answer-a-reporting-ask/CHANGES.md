# What changed from the captured text

The text is the 'answer-a-reporting-ask' skill of Grok Bot's marketplace template marketing-analyst, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "and when reporting-ask-watch finds one in the mailbox the user named." → "and when a routine the user set up finds one in the mailbox the user named." — The template's reporting-ask-watch routine doesn't come with the skill; the user sets up a routine by asking.
- "2. Run ingest-exports so the answer" → "2. Run ingest-marketing-exports so the answer" — Atlas's name for the template's ingest-exports.
- "Use the formulas in ingest-exports and nothing else." → "Use the formulas in ingest-marketing-exports and nothing else." — Atlas's name for the template's ingest-exports.
- "7. Log the ask in /workspace/analytics/asks.md:" → "7. Log the ask in `analytics/asks.md` (the Project folder ingest-marketing-exports keeps):" — Grok's bot kept its analytics files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.
- "Draft the reply, do not send it." → "Draft the reply." — Atlas sends an email or posts to Slack only through that action's review card (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on a yes in the chat.
- "Save the draft in the mail drafts folder when Gmail is connected, show it in full in chat, and end with one line: "Draft only. Say send and I send it, or copy it out."" → "Save the draft with SaveEmailDraft when the user's mail is connected and show it in full in chat. It goes out only through DraftExternalMessage's review card, or the user copies it out." — Atlas sends an email or posts to Slack only through that action's review card (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on a yes in the chat.
- "Send, reply, or post without an explicit yes in that conversation." → "Send, reply, or post except through its review card." — Atlas sends an email or posts to Slack only through that action's review card (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on a yes in the chat.

## Frontmatter

- `name` is answer-a-reporting-ask, Atlas's name for the template's 'answer-a-reporting-ask'.
- `description` was rewritten: the template's said it never sends; in Atlas a reply goes out through its review card, and tally's Slack-channel variant is merged in.

## Merged: tally's `Answer a reporting ask`

Tally's "Answer a reporting ask" is a near-duplicate of this one; one copy is kept. Its Slack-channel delivery variant comes in as a section, posting through DraftExternalMessage's review card instead of on a yes in the chat.

## Added

- "## When the ask arrives in a Slack channel Write the reply short enough to read in a channel: the number, the comparison the ask implies, and one line of context, three or four lines in all. A full table belongs in the report. No greeting, no closing question. When the metric, the platform or the period is unclear, ask the user, never the person who posted the ask. Show the user the draft and the channel it would go to; it posts only through DraftExternalMessage's review card, as written unless the user edits it. With no Slack connected, the user pastes the ask here and copies the reply out." — Tally's Slack-channel delivery variant (the manifest's note), sent through Atlas's card. Atlas sends an email or posts to Slack only through that action's review card (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on a yes in the chat.

## Not taken

- "Show the user the draft and the channel it would go to, then stop. Post only on an explicit yes, and post it as written unless they edit it." — Replaced by DraftExternalMessage's review card in the added section.
- "Log the ask, the draft, and whether it went out under paid media reports." — The base logs every ask in the Project's analytics folder.
- "Answer from the mapped exports and the metrics history only." — The base's steps say it, reading live views first.
