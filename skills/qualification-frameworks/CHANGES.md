# What changed from the captured text

The text is the 'qualification-frameworks' skill of Grok Bot's marketplace template deal-qualification, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "If memory holds a custom framework (set in `getting-started`), score" → "If memory holds a custom framework (the user's own, saved when they described it), score" — The template's getting-started skill, which set the framework, isn't imported; Atlas saves what the user says about their framework in memory.

## Renamed

- "rep" → "user", in 1 place — Atlas's word for the person it works for (AGENTS.md, Terminology).

## Frontmatter

- `name` is qualification-frameworks, Atlas's name for the template's 'qualification-frameworks'.
- `description` is the template's own description of the skill.
