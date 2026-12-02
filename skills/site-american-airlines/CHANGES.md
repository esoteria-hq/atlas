# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "The link in a Book ask is made from Google Flights' Book with American option for those flights, followed to the aa.com page it opens, so it is that handoff without the browser clicks." — Atlas has no flight cards, so no Book ask carries a link made from Google Flights' handoff.

## Renamed beyond single names

- "call `FlightSearch` with `airlines` set to `{"include": ["AA"]}` when it is in your tools, or else read American's rows with the Google Flights playbook." became "read American's rows with the `site-google-flights` skill.". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares. One site playbook naming another is that site's guide, `site-<site>` (mapping table: the <Site> playbook → the `site-<site>` skill).
- "Answer from `FlightSearch` with `airlines` set to `{"include": ["AA"]}`, or read American's rows with the Google Flights playbook." became "Read American's rows with the `site-google-flights` skill.". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares. One site playbook naming another is that site's guide, `site-<site>` (mapping table: the <Site> playbook → the `site-<site>` skill).
- "`FlightSearch` and Google Flights show cash fares only." became "Google Flights shows cash fares only.". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares.
- "the parent decides: a signed-in hand-off on the box and the same snippet again, or cash fares from `FlightSearch` with a note" became "the parent decides: a sign-in on the cloud computer by the `sign-in` skill's order (FillVaultLogin, the Secure Form, then Take over) and the same snippet again, or cash fares from Google Flights with a note". Grok's signed-in hand-off is its parent handing the computer to the user to sign in; in Atlas the parent signs in by the `sign-in` skill's order, which ends with Take over (RequestTakeOver): FillVaultLogin with a saved login, the Secure Form, then Take over. Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares.
- "with the Google Flights link `FlightDetails` gave for these flights when you have one" became "with the Google Flights link for these flights from a read of Google Flights when you have one". Atlas has no FlightDetails tool; the Google Flights link for these flights comes from a read of Google Flights (the `site-google-flights` skill).
- "The subagent clicks that handoff itself," became "The subagent clicks Google Flights' Book with American handoff itself,". The sentence that named the handoff is deleted (Atlas has no flight cards), so this one names it.
- "before the payment widget." became "before the payment SendToUser (type widget) question.". Grok's question widget is Atlas's SendToUser (type widget).
- "from FlightSearch, a card, or the search section," became "from Google Flights or the search section,". Atlas has no FlightSearch tool and no flight cards, so a pick comes from Google Flights (the `site-google-flights` skill) or from this site.
- "Fill `<CHECKOUT LINK>` with the `checkoutUrl` in the user's Book request only when its host is" became "Fill `<CHECKOUT LINK>` with a link to these flights that the user sent only when its host is". Atlas has no flight cards, so no Book button sends a Book request with a checkoutUrl; a link to these flights that the user sent is the same kind of start (mapping table: checkoutUrl).

## Can't-do lines added

Nothing was added.

## Added

- Atlas frontmatter (`name`, `description`). Grok's catalog line for this guide was not captured on 19 Nov, so the description was written from the guide's own jobs (its "Jobs in this file" line), in the style of the other site guides (GLOSSARY.md, Site guide).
- "A bot wall on this site is rarer when the user's Mac route is on, since the browser then goes out through their own connection; the terminal never does. If a wall stops the work and the Mac route is off, say once that switching on "Browsing through this Mac" on Atlas's Connectors page on their Mac can help." — The Mac route carries the cloud computer's browsing over the user's own connection (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md); its switch is the Connectors page's "Browsing through this Mac" on the Mac.
