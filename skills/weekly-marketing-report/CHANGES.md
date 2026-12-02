# What changed from the captured text

The text is the 'weekly-report' skill of Grok Bot's marketplace template marketing-analyst, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "On the weekly routine, or when the user asks" → "When a weekly report routine the user set up runs, or when the user asks" — The template's routine doesn't come with the skill; the user sets up a routine by asking.
- "metrics-history.csv and ledger.csv after a fresh ingest-exports run," → "metrics-history.csv and ledger.csv after a fresh ingest-marketing-exports run," — Atlas's name for the template's ingest-exports.
- "plus the ACCOUNTS entry, the column map," → "plus `analytics/accounts.md`, the column map," — The accounts list the template's setup wrote lives in the Project's analytics folder.
- "1. Run ingest-exports first." → "1. Run ingest-marketing-exports first." — Atlas's name for the template's ingest-exports.
- "Save to /workspace/analytics/reports/<date>-weekly.md and the HTML beside it." → "Save to `analytics/reports/<date>-weekly.md` and the HTML beside it, in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its analytics files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.
- "Attach the HTML and the charts with 5 lines in chat:" → "Attach the HTML and the charts (PublishFile, then each file on a MEDIA: line) with 5 lines in chat:" — Atlas attaches a made file by publishing it and naming it on a MEDIA: line.
- "Deliver to the saved destination as a draft the user approves before anything is posted or sent." → "Deliver it where the user asked: an email or a Slack post goes out only through its review card (DraftExternalMessage)." — Atlas sends an email or posts to Slack only through that action's review card (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on a yes in the chat.
- "Post or send without an explicit yes." → "Post or send except through its review card." — Atlas sends an email or posts to Slack only through that action's review card (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on a yes in the chat.

## Frontmatter

- `name` is weekly-marketing-report, Atlas's name for the template's 'weekly-report': the template's name with what it reports on (marketing), so a weekly marketing report request finds it.
- `description` was rewritten: The template's routine doesn't come with the skill; the user sets up a routine by asking. Tally's weekly paid media report and its "What moved and why", merged in, add the paid media and why-it-moved requests.

## Merged: tally's `Weekly paid media report`

Tally's weekly paid media report is a near-duplicate of this one, which is more rigorous. Its partial-week rule, its no-prior-week baseline and its rounding come in.

## Added

- "Never compare a partial week to a full one. With no prior week in history, build the baseline and say the comparisons start next week." — Tally's partial-week rule and its fallback for a first week.
- "Money rounds to whole units, rates to one decimal." — Tally's rounding rule.

## Not taken

- "Hand the figures to What moved and why for the commentary. Do not write the commentary twice." — What moved and why is merged into this skill's commentary step.
- "Save the report dated under paid media reports, write the period's figures to the metrics history, and attach it here. Anything that posts or emails goes out as a draft first." — The base's Deliver section says it, with Atlas's review card for a send.

## Merged: tally's `What moved and why`

Tally's "What moved and why" writes a report's commentary. Its order, its decomposition, its tie to the data, its ban on filler causes and its thin-sample line join the commentary step.

## Added

- "Explain the moves in this order: the biggest change in spend, then in CPA, then in ROAS when conversion value exists. Decompose each with the columns you have: a CPA move is a CPC move or a conversion-rate move, and a CPC move is a CTR move or a CPM move; say which one carries the change and how much of it. Tie it to something visible in the data (a campaign that started or stopped, a budget shift in daily spend, a new ad set, an impression swing) and name the campaign. Never reach for seasonality, algorithm changes or market conditions as filler. Fewer than about 30 conversions on a platform in the period gets a line saying the CPA move sits inside the noise." — Tally's decomposition order (the manifest's note), in the commentary step.

## Not taken

- "The commentary belongs inside the report, so hand it back to the report skill instead of sending it on its own." — It is now a step of the report itself.
- "Keep it to three to five lines for a week, four to six for a month." — The base's Structure already sets the commentary's length.
