# What changed from the captured text

The text is the 'Post-event recap' skill of Grok Bot's marketplace template event-producer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Never send a thank you, a follow-up, or a survey without a yes." → "A thank you, a follow-up, or a survey goes out only when the user asks, each on Atlas's card for that send." — Atlas sends on the user's request through the card for that send (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on the template's own rule.
- "Save under the event folder as the dated recap," → "Save it as the dated recap in the event's folder (`events/<event>-<date>/` in the Project selected for this work, project_list)," — The event's files live in its folder in the Project, as the event brief set up.

## Frontmatter

- `name` is post-event-recap, Atlas's name for the template's 'Post-event recap', in kebab-case.
- `description` was rewritten: The template's routine doesn't come with the skill; the user sets one up by asking.
