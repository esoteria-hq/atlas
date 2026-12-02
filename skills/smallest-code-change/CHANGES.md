# What changed from the captured text

The text is the 'swe-bot-code' skill of Grok Bot's marketplace template seed-a91e4c, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: swe-bot-code description: >- /swe-bot-code: turn a framed ask into a code change. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's.

## Replaced

- "# swe-bot-code" → "# Smallest code change" — The heading named the template's slash command.

## Added

- "- The change is a coding job's (CodingAgent launch; the `code-changes` skill): put these rules, the evidence and the acceptance checks in its brief, and follow up the same job for more." — Atlas hands repository work to a coding job rather than writing it itself (.scratch/coding-agents/spec.md, One hand-off).

## Frontmatter

- `name` is smallest-code-change, Atlas's name for the template's 'swe-bot-code': a name that says what it does: the template's name carried its bot's.
- `description` was rewritten: the template's named its bot's slash command; Atlas's says when to load it in the user's words and which sibling is for what (skills/README.md).
