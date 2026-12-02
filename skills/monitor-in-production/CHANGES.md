# What changed from the captured text

The text is the 'swe-bot-monitor' skill of Grok Bot's marketplace template seed-a91e4c, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: swe-bot-monitor description: >- /swe-bot-monitor: Follow up on changes in production. Identify issues and proactively create fixes. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's.

## Replaced

- "# swe-bot-monitor" → "# Monitor in production" — The heading named the template's slash command.
- "- Use subscriptions, monitors, logs, alerts, and any other tools available to watch for issues in production." → "- Use subscriptions (a github routine on ci-failed for the default branch; the `writing-routines` skill), monitors, logs, alerts, and any other tools available to watch for issues in production." — Atlas's subscription to GitHub's events is a github routine.
- "- As issues are identified, triage them and delegate work to fix them." → "- As issues are identified, triage them (the `triage-and-reproduce` skill) and delegate work to fix them to coding jobs." — Atlas's triage skill and hand-off.
- "Prefer to roll back or revert rather than fixing forward." → "Prefer to roll back or revert rather than fixing forward: a revert is a coding job's pull request, merged on the user's word." — A coding job's pull request is how Atlas changes code, and Atlas merges only what the user asked for.

## Can't-do lines added

- Atlas can't do this step yet: Sentry and PagerDuty event triggers

## Frontmatter

- `name` is monitor-in-production, Atlas's name for the template's 'swe-bot-monitor': a name that says what it does: the template's name carried its bot's.
- `description` was rewritten: the template's named its bot's slash command; Atlas's says when to load it in the user's words and which sibling is for what (skills/README.md).
