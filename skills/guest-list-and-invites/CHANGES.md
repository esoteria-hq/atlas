# What changed from the captured text

The text is the 'Guest list and invites' skill of Grok Bot's marketplace template event-producer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Never send an invite, a reminder, or a follow-up." → "Send an invite, a reminder, or a follow-up only when the user asks you to, and then on Atlas's card for that send." — Atlas sends on the user's request through the card for that send (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on the template's own rule.
- "Save under the event folder as the guest list." → "Save it as the guest list in the event's folder (`events/<event>-<date>/` in the Project selected for this work, project_list)." — The event's files live in its folder in the Project, as the event brief set up.

## Added

- "What is worth keeping about a guest beyond this event (what they work on, who they should meet) goes on their Rolodex page (ReadRolodexFile, then UpdateRolodex (action write)); health and access notes stay in the guest list." — Atlas keeps what it knows about the user's people on their Rolodex pages. Health and access notes stay with the event, as the skill's own privacy line asks.

## Frontmatter

- `name` is guest-list-and-invites, Atlas's name for the template's 'Guest list and invites', in kebab-case.
- `description` is the template's own description of the skill.
