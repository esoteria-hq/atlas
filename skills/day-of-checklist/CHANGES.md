# What changed from the captured text

The text is the 'Day-of checklist' skill of Grok Bot's marketplace template event-producer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Save under the event folder as the day-of checklist." → "Save it as the day-of checklist in the event's folder (`events/<event>-<date>/` in the Project selected for this work, project_list)." — The event's files live in its folder in the Project, as the event brief set up.

## Frontmatter

- `name` is day-of-checklist, Atlas's name for the template's 'Day-of checklist', in kebab-case.
- `description` is the template's own description of the skill.
