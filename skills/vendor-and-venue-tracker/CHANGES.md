# What changed from the captured text

The text is the 'Vendor and venue tracker' skill of Grok Bot's marketplace template event-producer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Never send vendor mail. When Gmail is connected, save it as a draft in their account and say it is sitting there unsent." → "Send vendor mail only when the user asks you to, and then on Atlas's card for that send (DraftExternalMessage). Otherwise, with their email connected, save it as a draft in their account (SaveEmailDraft) and say it is sitting there unsent." — Atlas sends on the user's request through the card for that send (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on the template's own rule.
- "Save under the event folder as the vendor tracker." → "Save it as the vendor tracker in the event's folder (`events/<event>-<date>/` in the Project selected for this work, project_list)." — The event's files live in its folder in the Project, as the event brief set up.

## Added

- "A vendor contact worth keeping past this event goes on their Rolodex page too (ReadRolodexFile, then UpdateRolodex (action write))." — Atlas keeps what it knows about the user's people on their Rolodex pages.

## Frontmatter

- `name` is vendor-and-venue-tracker, Atlas's name for the template's 'Vendor and venue tracker', in kebab-case.
- `description` is the template's own description of the skill.
