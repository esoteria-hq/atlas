# What changed from the captured text

The text is the 'monthly-report' skill of Grok Bot's marketplace template marketing-analyst, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "On the monthly routine, or when the user asks" → "When a monthly report routine the user set up runs, or when the user asks" — The template's routine doesn't come with the skill; the user sets up a routine by asking.
- "Everything weekly-report uses," → "Everything weekly-marketing-report uses," — Atlas's name for the template's weekly-report.
- "1. Run ingest-exports, which reads" → "1. Run ingest-marketing-exports, which reads" — Atlas's name for the template's ingest-exports.
- "2. Everything in weekly-report steps 2 through 5," → "2. Everything in weekly-marketing-report steps 2 through 5," — Atlas's name for the template's weekly-report.
- "Source labels follow the weekly-report rule:" → "Source labels follow the weekly-marketing-report rule:" — Atlas's name for the template's weekly-report.
- "Save to /workspace/analytics/reports/<date>-monthly.md and the HTML beside it." → "Save to `analytics/reports/<date>-monthly.md` and the HTML beside it, in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its analytics files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.
- "Attach the HTML and the charts with 6 lines in chat. Deliver to the saved destination as a draft." → "Attach the HTML and the charts (PublishFile, then each file on a MEDIA: line) with 6 lines in chat. Deliver it where the user asked: an email or a Slack post goes out only through its review card (DraftExternalMessage)." — Atlas attaches a made file by publishing it and naming it on a MEDIA: line. Atlas sends an email or posts to Slack only through that action's review card (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on a yes in the chat.
- "Send without an explicit yes." → "Send except through its review card." — Atlas sends an email or posts to Slack only through that action's review card (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on a yes in the chat.

## Frontmatter

- `name` is monthly-marketing-report, Atlas's name for the template's 'monthly-report': the template's name with what it reports on (marketing), so a monthly marketing report request finds it.
- `description` was rewritten: The template's routine doesn't come with the skill; the user sets up a routine by asking. Tally's monthly paid media report, merged in, adds its month-to-date offer.

## Merged: tally's `Monthly paid media report`

Tally's monthly paid media report is a near-duplicate of this one. Its month-to-date read against the same days of last month, its started-or-stopped campaigns and its note on a changed column map come in.

## Added

- "When they ask mid-month, say the month hasn't closed and offer a month-to-date read against the same days of last month instead." — Tally's month-to-date offer (the manifest's note).
- "Name any campaign that started or stopped during the month." — Tally's started-or-stopped campaigns.
- "A month in which a platform's column map changed gets a note naming the figures that aren't comparable." — Tally's fallback for a changed column map.

## Not taken

- "Write the commentary through What moved and why, then one short list of what to change next month, each item tied to a number in the report." — The base's read and its questions for the user cover it; What moved and why is merged into weekly-marketing-report's commentary step, which this report follows.
- "Save dated under paid media reports, update the metrics history, and attach it. Delivery to a channel or an inbox goes as a draft." — The base's Deliver section says it, with Atlas's review card for a send.
