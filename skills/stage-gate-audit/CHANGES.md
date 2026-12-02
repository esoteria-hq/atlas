# What changed from the captured text

The text is the 'stage-gate-audit' skill of Grok Bot's marketplace template deal-qualification, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "The `friday-stage-audit` routine, or on demand" → "A weekly audit routine the user set up, or on demand" — The template's friday-stage-audit routine doesn't come with the skill; the user sets up a routine by asking.
- "from whichever recorder is connected (Gong, Granola, or both)" → "from Atlas's own recordings (ReadMeetingTranscript) and whichever recorder is connected (Fireflies, Gong or Granola)" — Atlas records meetings itself and reads Fireflies; Gong and Granola come through hosted connectors.

## Renamed

- "rep" → "user", in 1 place — Atlas's word for the person it works for (AGENTS.md, Terminology).

## Frontmatter

- `name` is stage-gate-audit, Atlas's name for the template's 'stage-gate-audit'.
- `description` is the template's own description of the skill.
