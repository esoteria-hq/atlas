# What changed from the captured text

The text is the 'pdc-modes' skill of Grok Bot's marketplace template pitch-deck-coach, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: pdc-modes description: >- Use with pitch-deck-coach for runtime modes: Review, Rebuild, Preflight, Prepare, and the internal mode playbooks. ---" — The skill's own frontmatter inside the captured text; the package's frontmatter replaces it.

## Replaced

- "The bot should infer modes from natural language." → "Atlas should infer modes from natural language." — Atlas is the coach; there is no bot.
- "render the workspace defined in the PDC Workspace skill." → "render the workspace defined in the `pitch-deck-coach-workspace` skill." — That skill's Atlas name.

## Frontmatter

- `name` is pitch-deck-coach-modes, Atlas's name for the template's 'pdc-modes': the template's pdc- prefix spelled out, so the name says which skill it goes with.
- `description` is the template's own description of the skill.
