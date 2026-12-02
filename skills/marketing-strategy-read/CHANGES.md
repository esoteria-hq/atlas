# What changed from the captured text

The text is the 'strategy-read' skill of Grok Bot's marketplace template market-researcher, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "The monthly routine, or when the user asks where the market is going or whether to change course." → "When a monthly routine the user set up runs, or when the user asks where the market is going or whether to change course." — The template's monthly routine doesn't come with the skill; the user sets up a routine by asking (writing-routines).
- "the baseline, and the ACCOUNTS entries." → "the baseline, and `_us/accounts.md`, all under the working root (market-capture-and-report)." — The ACCOUNTS entries were facts the template's setup wizard (not imported) saved in its bot's memory; in Atlas they are a file in the Project the working root names.
- "One page in chat plus the report from capture-and-report." → "One page in chat plus the report from market-capture-and-report." — Atlas's name for the template's capture-and-report, which would otherwise read as a generic capture skill.
- "If a move needs copy, a page change, an ad, or a report, produce the brief for it and offer it to a teammate that does that job if one exists. Otherwise hand it to the user. A spend, a publish, or a send is always the user's explicit yes." → "If a move needs copy, a page change, an ad, or a report, produce the brief for it and hand it to the user. A spend, a publish, or a send goes out only through its action's review card." — Atlas has no teammate bots (.scratch/template-skills/spec.md); the brief comes to the user. Atlas sends, publishes and spends through the action's review card, not on a yes in the chat (docs/adr/2026-10-15-requests-authorize-ordinary-work.md).

## Frontmatter

- `name` is marketing-strategy-read, Atlas's name for the template's 'strategy-read': the template's strategy-read, named for what it reads so it isn't mistaken for a business strategy skill.
- `description` was rewritten: The template's monthly routine doesn't come with the skill; the user sets up a routine by asking.
