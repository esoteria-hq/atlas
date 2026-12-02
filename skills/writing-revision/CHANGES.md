# What changed from the captured text

The text is the 'Writing revision' skill of Grok Bot's marketplace template writing-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: Writing revision description: >- Draft or revise any kind of writing so it is clearer, better structured, and more effective for its audience. Use for essays, emails, memos, articles, narratives, speeches, social posts, marketing copy, personal writing, documentation, technical writing, reports, proposals, and mixed-format prose while preserving meaning and facts. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's frontmatter above the text, and a second block would show as body text.

## Frontmatter

- `name` is writing-revision, Atlas's name for the template's 'Writing revision', in kebab-case.
- `description` is the template's own description of the skill.
