# What changed from the captured text

The text is the 'Guest travel and hotels' skill of Grok Bot's marketplace template event-producer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Draft it, do not send it." → "Draft it; it goes out only when the user asks, on Atlas's card for that send." — Atlas sends on the user's request through the card for that send (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on the template's own rule.
- "Never book a room, a flight, or a car, and never handle a card number." → "Book a room, a flight, or a car only when the user asks you to, and then on Atlas's purchase card (RequestCardPurchase, or the card the booking site's pay button raises); never handle a card number yourself." — Atlas books on the user's request through its purchase card, never outside it.
- "Save under the event folder as the guest travel sheet." → "Save it as the guest travel sheet in the event's folder (`events/<event>-<date>/` in the Project selected for this work, project_list)." — The event's files live in its folder in the Project, as the event brief set up.

## Frontmatter

- `name` is guest-travel-and-hotels, Atlas's name for the template's 'Guest travel and hotels', in kebab-case.
- `description` is the template's own description of the skill.
