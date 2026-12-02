# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "for what `FlightSearch` and Google Flights cannot give:" became "for what Google Flights cannot give:". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares.
- "a flight neither lists" became "a flight it doesn't list". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares.
- "Plain cash fares and schedules go to `FlightSearch` with `airlines.include` set to `["AC"]` first, then to the Google Flights playbook." became "Plain cash fares and schedules go to the `site-google-flights` skill.". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares. One site playbook naming another is that site's guide, `site-<site>` (mapping table: the <Site> playbook → the `site-<site>` skill).
- "When `FlightSearch` or Google Flights has not been tried for the route, use it; otherwise tell the user Air Canada's page could not be read and give what those sources showed." became "When Google Flights has not been tried for the route, use it; otherwise tell the user Air Canada's page could not be read and give what it showed.". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares.
- "the parent decides: a signed-in hand-off on the box and the same steps again," became "the parent decides: a sign-in on the cloud computer by the `sign-in` skill's order (FillVaultLogin, the Secure Form, then Take over) and the same steps again," (2 times). Grok's signed-in hand-off is its parent handing the computer to the user to sign in; in Atlas the parent signs in by the `sign-in` skill's order, which ends with Take over (RequestTakeOver): FillVaultLogin with a saved login, the Secure Form, then Take over.
- "from FlightSearch, a card, or the search section," became "from Google Flights or the search section,". Atlas has no FlightSearch tool and no flight cards, so a pick comes from Google Flights (the `site-google-flights` skill) or from this site.
- "Fill `<CHECKOUT LINK>` with the `checkoutUrl` in the user's Book request only when its host is" became "Fill `<CHECKOUT LINK>` with a link to these flights that the user sent only when its host is". Atlas has no flight cards, so no Book button sends a Book request with a checkoutUrl; a link to these flights that the user sent is the same kind of start (mapping table: checkoutUrl).

## Can't-do lines added

Nothing was added.

## Added

- Atlas frontmatter (`name`, `description`). Grok's catalog line for this guide was not captured on 19 Nov, so the description was written from the guide's own jobs (its "Jobs in this file" line), in the style of the other site guides (GLOSSARY.md, Site guide).
- "A bot wall on this site is rarer when the user's Mac route is on, since the browser then goes out through their own connection; the terminal never does. If a wall stops the work and the Mac route is off, say once that switching on "Browsing through this Mac" on Atlas's Connectors page on their Mac can help." — The Mac route carries the cloud computer's browsing over the user's own connection (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md); its switch is the Connectors page's "Browsing through this Mac" on the Mac.
