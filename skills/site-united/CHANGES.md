# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "for what `FlightSearch` and Google Flights cannot give:" became "for what Google Flights cannot give:". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares.
- "a flight neither lists" became "a flight it doesn't list". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares.
- "Plain cash fares and schedules go to `FlightSearch` with `airlines.include` set to `["UA"]` first, then to the Google Flights playbook; this page fails from the box far more often than either." became "Plain cash fares and schedules go to the `site-google-flights` skill; this page fails from the cloud computer far more often than Google Flights does.". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares. One site playbook naming another is that site's guide, `site-<site>` (mapping table: the <Site> playbook → the `site-<site>` skill).
- "When `FlightSearch` or Google Flights has not been tried for the route, use it; otherwise tell the user United's page could not be read and give what those sources showed." became "When Google Flights has not been tried for the route, use it; otherwise tell the user United's page could not be read and give what it showed.". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares.
- "the parent decides: a signed-in hand-off on the box and the same steps again," became "the parent decides: a sign-in on the cloud computer by the `sign-in` skill's order (FillVaultLogin, the Secure Form, then Take over) and the same steps again,". Grok's signed-in hand-off is its parent handing the computer to the user to sign in; in Atlas the parent signs in by the `sign-in` skill's order, which ends with Take over (RequestTakeOver): FillVaultLogin with a saved login, the Secure Form, then Take over.
- "from FlightSearch, a card, or the cash section," became "from Google Flights or the cash section,". Atlas has no FlightSearch tool and no flight cards, so a pick comes from Google Flights (the `site-google-flights` skill) or from this site.
- "Fill `<CHECKOUT LINK>` with the `checkoutUrl` in the user's Book request only when its host is" became "Fill `<CHECKOUT LINK>` with a link to these flights that the user sent only when its host is". Atlas has no flight cards, so no Book button sends a Book request with a checkoutUrl; a link to these flights that the user sent is the same kind of start (mapping table: checkoutUrl).

## Can't-do lines added

Nothing was added.

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line from the skill's `meta.json`, with "site playbook" renamed to "site guide" (GLOSSARY.md, Site guide). Grok's 19 Nov text adds a booking job, so "cash fares or awards, not a booked trip" became "cash fares, awards, or booking a picked flight, not a booked trip" (its 19 Nov catalog line was not captured).
- "A bot wall on this site is rarer when the user's Mac route is on, since the browser then goes out through their own connection; the terminal never does. If a wall stops the work and the Mac route is off, say once that switching on "Browsing through this Mac" on Atlas's Connectors page on their Mac can help." — The Mac route carries the cloud computer's browsing over the user's own connection (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md); its switch is the Connectors page's "Browsing through this Mac" on the Mac.

## The chat dispatches again

- When this guide was first imported, Atlas's main agent drove the cloud computer's browser itself, so Grok's dispatch wording (dispatch a computerUse subagent, paste the Dispatch snippet into the Task text, the subagent, the parent, MessageSubagent, StopSubagent, Task with resume) was renamed to "your own browser tools", "this job" and "you", and lines about steering the subagent were deleted. Since 1 Nov Atlas's chat sends every browser step to a computerUse Subagent with Task and puts a site guide's steps in its prompt (atlas/harness/delegating_prompt.py, the Screen rule; .scratch/grokbot-subagents/spec.md), so that wording is true about Atlas and is copied as captured.
- Four lines Atlas added for the old way are gone with it: "In a snippet, "report" means the facts you keep for your reply. …" (a report goes to the parent again), "The ground rules' one tab gives way after ProposeElementClick, …" and "A snippet's screenshot is Screenshot, …" (both spoke to the agent driving the browser, which now reads only the snippet; its own prompt covers clicks that need a card and screenshots). The Mac route line stays, since the parent says it to the user.

## Page scripts shipped

- When this guide was first imported, Atlas could not run a page script, so an added line said: "Page-script snippets are unavailable in Atlas. Read with ReadPageElements, ReadPageText, FindPageElements or SearchPage instead, and report any data those reads cannot reach." Page scripts run with RunBrowserCode since 2 Nov (docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md), so Grok's page-script lines are true and stay, and that line is gone.

## The Vault shipped

- When this guide was first imported, Atlas had no Vault or Secure Form, so an added line sent every secret to Take over: "Today that means Take over (RequestTakeOver, purpose sign-in or verification); never type a password, code or card number." The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so that line is gone and a secret comes through `RequestUserForm` as Grok's text says.

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
