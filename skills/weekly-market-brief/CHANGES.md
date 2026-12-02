# What changed from the captured text

The text is the 'weekly-brief' skill of Grok Bot's marketplace template market-researcher, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "The weekly routine, or when the user says run the brief." → "When a weekly routine the user set up runs, or when the user says run the brief." — The template's weekly routine doesn't come with the skill; the user sets up a routine by asking (writing-routines).
- "1. Re-read the BASELINE entry, `_us/baseline.md`, CORE TERMS, the ACCOUNTS entries, and each competitor's index.md." → "1. Re-read `_us/baseline.md`, CORE TERMS (`_us/core-terms.md`), `_us/accounts.md` (which platforms the user signs in to and the competitors watched), and each competitor's index.md, under the working root (market-capture-and-report). When the baseline or the competitor list isn't there yet, ask the user for their positioning and the competitors to watch, and write it there." — The BASELINE, CORE TERMS and ACCOUNTS entries were facts the template's setup wizard (not imported) saved in its bot's memory; in Atlas they are files in the Project the working root names, filled by asking the user.
- "follow connect-accounts," → "follow read-dashboards-without-a-connector," — The template's connect-accounts is merged into Atlas's read-dashboards-without-a-connector.
- "8. Build the report per capture-and-report and attach it. Deliver in this chat, or to the Slack channel saved at setup, never both unless asked." → "8. Build the report per market-capture-and-report and attach it. Deliver in this chat, or to the Slack channel the user named (DraftExternalMessage, on its card), never both unless asked." — Atlas's name for capture-and-report; the Slack channel was saved by the setup wizard, which isn't imported, and a Slack post goes out through DraftExternalMessage's review card.
- "When a counter-move needs copy, a page change, an ad build, or a report, produce the brief for it first. Then, if a teammate that does that job exists, offer to send it with SendToAgent. If none exists, the artifact is the deliverable. Never wait on a teammate, and never let a teammate approve a publish, a spend, or a send." → "When a counter-move needs copy, a page change, an ad build, or a report, produce the brief for it; the brief is the deliverable. A publish, a spend, or a send goes out only through its action's review card." — Atlas has no teammate bots (.scratch/template-skills/spec.md); the brief comes to the user. Atlas sends, publishes and spends through the action's review card, not on a yes in the chat (docs/adr/2026-10-15-requests-authorize-ordinary-work.md).

## Frontmatter

- `name` is weekly-market-brief, Atlas's name for the template's 'weekly-brief': the template's weekly-brief, named for the market it briefs on so it isn't mistaken for another weekly brief.
- `description` was rewritten: The template's weekly routine doesn't come with the skill; the user sets up a routine by asking.
