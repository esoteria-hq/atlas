# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "beyond the fare rules the flight tools return" — Atlas has no flight tools that return fare rules (the `flight-booking` skill).

## Renamed beyond single names

- "for what `FlightSearch` and Google Flights cannot give:" became "for what Google Flights cannot give:". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares.
- "a flight neither lists" became "a flight it doesn't list". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares.
- "Plain cash fares and schedules go to `FlightSearch` with `airlines.include` set to `["B6"]` first, then to the Google Flights playbook; this page fails from the box far more often than either." became "Plain cash fares and schedules go to the `site-google-flights` skill; this page fails from the cloud computer far more often than Google Flights does.". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares. One site playbook naming another is that site's guide, `site-<site>` (mapping table: the <Site> playbook → the `site-<site>` skill).
- "When `FlightSearch` or Google Flights has not been tried for the route, use it; a fare-tier question gets the fare rules the flight tools return, or a note that JetBlue's tiers could not be read. When rows never render, use those sources for that search;" became "When Google Flights has not been tried for the route, use it; a fare-tier question gets a note that JetBlue's tiers could not be read. When rows never render, use Google Flights for that search;". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares.
- "before the payment widget." became "before the payment SendToUser (type widget) question.". Grok's question widget is Atlas's SendToUser (type widget).
- "from FlightSearch, a card, or the search section," became "from Google Flights or the search section,". Atlas has no FlightSearch tool and no flight cards, so a pick comes from Google Flights (the `site-google-flights` skill) or from this site.
- "Fill `<CHECKOUT LINK>` with the `checkoutUrl` in the user's Book request only when its host is" became "Fill `<CHECKOUT LINK>` with a link to these flights that the user sent only when its host is". Atlas has no flight cards, so no Book button sends a Book request with a checkoutUrl; a link to these flights that the user sent is the same kind of start (mapping table: checkoutUrl).

## Can't-do lines added

Nothing was added.

## Added

- Atlas frontmatter (`name`, `description`). Grok's catalog line for this guide was not captured on 19 Nov, so the description was written from the guide's own jobs (its "Jobs in this file" line), in the style of the other site guides (GLOSSARY.md, Site guide).
- "A bot wall on this site is rarer when the user's Mac route is on, since the browser then goes out through their own connection; the terminal never does. If a wall stops the work and the Mac route is off, say once that switching on "Browsing through this Mac" on Atlas's Connectors page on their Mac can help." — The Mac route carries the cloud computer's browsing over the user's own connection (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md); its switch is the Connectors page's "Browsing through this Mac" on the Mac.
