# What changed from the captured text

The text is the 'spend-watch' skill of Grok Bot's marketplace template marketing-analyst, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Never a number this bot picked." → "Never a number Atlas picked." — The bot is Atlas.
- "Store one row per rule in /workspace/analytics/thresholds.md:" → "Store one row per rule in `analytics/thresholds.md` (the Project folder ingest-marketing-exports keeps):" — Grok's bot kept its analytics files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.
- "2. Run ingest-exports." → "2. Run ingest-marketing-exports." — Atlas's name for the template's ingest-exports.
- "Write every crossing and every suppression to /workspace/analytics/checks/<date>.md" → "Write every crossing and every suppression to `analytics/checks/<date>.md`" — The analytics files live in the Project folder this skill names above.
- "then append fired rules to /workspace/analytics/alerts.md." → "then append fired rules to `analytics/alerts.md`." — The analytics files live in the Project folder this skill names above.
- "Post an alert anywhere without a saved destination and an explicit yes." → "Post an alert anywhere the user didn't ask for, or except through its review card (DraftExternalMessage)." — Atlas sends an email or posts to Slack only through that action's review card (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on a yes in the chat.

## Frontmatter

- `name` is ad-spend-watch, Atlas's name for the template's 'spend-watch': the template's name with what it watches (ad spend), so an ad spend request finds it.
- `description` was rewritten: The template's routine doesn't come with the skill; the user sets up a routine by asking. The ad spend words let Skill find it for an ad spend request.
