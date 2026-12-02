# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "so when FlightSearch has no Allegiant fares, allegiantair.com is the only source." became "so allegiantair.com is the only source.". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares.
- "The snippet never opens the `checkoutUrl` in the user's Book request:" became "The snippet never opens a link to these flights that the user sent:". Atlas has no flight cards, so no Book button sends a Book request with a checkoutUrl; a link to these flights that the user sent is the same kind of start (mapping table: checkoutUrl).
- "from FlightSearch, a card, or the search section," became "from Google Flights or the search section,". Atlas has no FlightSearch tool and no flight cards, so a pick comes from Google Flights (the `site-google-flights` skill) or from this site.

## Can't-do lines added

Nothing was added.

## Added

- Atlas frontmatter (`name`, `description`). Grok's catalog line for this guide was not captured on 19 Nov, so the description was written from the guide's own jobs (its "Jobs in this file" line), in the style of the other site guides (GLOSSARY.md, Site guide).
- "A bot wall on this site is rarer when the user's Mac route is on, since the browser then goes out through their own connection; the terminal never does. If a wall stops the work and the Mac route is off, say once that switching on "Browsing through this Mac" on Atlas's Connectors page on their Mac can help." — The Mac route carries the cloud computer's browsing over the user's own connection (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md); its switch is the Connectors page's "Browsing through this Mac" on the Mac.
