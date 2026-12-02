# What changed from the captured text

The text is the 'engineering-lead-digest' skill of Grok Bot's marketplace template engineering-lead, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: engineering-lead-digest description: Write the short status digest that replaces a stream of individual updates. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's.

## Replaced

- "- Link PRs and agents instead of pasting logs." → "- Link PRs and name coding jobs instead of pasting logs." — A coding job shows as its card in the chat that launched it; it has no link of its own.

## Frontmatter

- `name` is engineering-digest, Atlas's name for the template's 'engineering-lead-digest': a name that says what it does: the template's name carried its bot's.
- `description` was rewritten: Atlas's says when to load it in the user's words and which sibling is for what (skills/README.md).
