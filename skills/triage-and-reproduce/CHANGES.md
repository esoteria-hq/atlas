# What changed from the captured text

The text is the 'swe-bot-triage' skill of Grok Bot's marketplace template seed-a91e4c, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: swe-bot-triage description: >- /swe-bot-triage: turn feedback into a reproduced issue and a framed ask for /swe-bot-code. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's.
- "Honor privacy mode." — Privacy mode was a setting of the template's bot; Atlas has none, and the rule after it stays.

## Replaced

- "# swe-bot-triage" → "# Triage and reproduce" — The heading named the template's slash command.
- "- Reproduce in the same product flow the user used. A code read or created agent is not proof." → "- Reproduce in the same product flow the user used, in the cloud computer's browser. A code read or a coding job's say-so is not proof." — Where Atlas reproduces; Atlas's coding agent is a coding job.
- "3. Hand /swe-bot-code a bounded ask with evidence, scope, and acceptance checks." → "3. Hand a coding job a bounded ask with evidence, scope, and acceptance checks (the `smallest-code-change` skill)." — The template's swe-bot-code is Atlas's smallest-code-change, whose change is a coding job's.

## Frontmatter

- `name` is triage-and-reproduce, Atlas's name for the template's 'swe-bot-triage': a name that says what it does: the template's name carried its bot's.
- `description` was rewritten: the template's named its bot's slash command; Atlas's says when to load it in the user's words and which sibling is for what (skills/README.md).
