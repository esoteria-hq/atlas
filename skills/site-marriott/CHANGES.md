# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "This page access was checked only from a test browser outside Grok Bot's production network, not from the box, so the box may meet" became "This page access was checked only from a test browser, not from a cloud computer, so the cloud computer may meet". Grok's dated note says where its own check ran; naming Atlas's production network would claim a check Atlas never ran, so the note names only the test browser and the cloud computer it was not run from.
- "the Booking.com or Expedia playbook" became "the `site-booking` or `site-expedia` skill" (2 times). One site playbook naming another is that site's guide, `site-<site>` (mapping table: the <Site> playbook → the `site-<site>` skill).

## Can't-do lines added

Nothing was added.

## Added

- Atlas frontmatter (`name`, `description`). Grok's catalog line for this guide was not captured on 19 Nov, so the description was written from the guide's own jobs (its "Jobs in this file" line), in the style of the other site guides (GLOSSARY.md, Site guide).
- "A bot wall on this site is rarer when the user's Mac route is on, since the browser then goes out through their own connection; the terminal never does. If a wall stops the work and the Mac route is off, say once that switching on "Browsing through this Mac" on Atlas's Connectors page on their Mac can help." — The Mac route carries the cloud computer's browsing over the user's own connection (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md); its switch is the Connectors page's "Browsing through this Mac" on the Mac.
