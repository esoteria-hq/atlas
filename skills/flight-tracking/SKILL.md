---
name: flight-tracking
description: "When the user asks whether their flight is on time, delayed or cancelled, which gate or terminal it uses, 'when's my flight?', or wants updates on a flight they booked, read this before you answer, even when you remember the time. Finding or booking a flight is flight-booking."
---

# Flight Tracking

## Answer a status question

- Identify the operating carrier, flight number, local departure date and airports from the request, Open items, memory or an authorized confirmation. Codeshares, repeated flight numbers and local dates make a flight number alone ambiguous. Use Flight Booking when the user is choosing a new flight.

- Read the dated flight's live status from a flight-status source such as FlightAware, even for "when's my flight?" or a remembered time, since an Open item or memory identifies the trip but does not verify its schedule. Confirm a consequential change with the operating airline or airport. Label scheduled, estimated and actual times as such, and add the terminal, gate or connection impact when it helps.

- A missing signal or a delayed feed establishes neither a cancellation nor a safe connection.

- A one-time status check does not create a watch, a goal or a routine.

## Start monitoring a booked trip

- Start monitoring when the user asks for ongoing updates on a booked flight. A connected mailbox is not required.

- Ask, in a live conversation, only for the flight or booking facts that monitoring needs and the context lacks. Resolve each exact dated leg before scheduling anything.

- Find the trip's owner before scheduling. Search with `UpdateOpenItems` and `UpdateRoutine` with action "get", use a matching Open item, otherwise reuse a matching active routine, and otherwise create one with `UpdateRoutine` with action "create". Never create a shadow goal, a duplicate routine, a travel database or a price-tracker entry.

- Keep confirmation references, ticket numbers and connector identifiers out of user-visible goal text.

## Keep the trip state

- Store the minimum machine-readable state in the routine's own memory (`UpdateRoutineProgress`). Use it only as the owner's job state.

- Record the booking and source fingerprints, the traveler relationship and count, the as-booked itinerary, the paid total and currency, the fare terms, the current facts, the last comparison and any pending fare candidate, the last notified facts and fingerprints, failure counts and the ids of the jobs that exist.

- Never store full messages, raw provider output, names, ticket numbers, identity documents, contact or payment details, loyalty numbers, Known Traveler Numbers or CLEAR identifiers.

## Schedule monitoring

- List routines with `UpdateRoutine` with action "get" and reuse an equivalent one instead of adding another. A routine that serves the trip's Open item names it with `open_item_id`, so closing the item stops it.

- The status routine reads the next active leg from the airline's flight-status page or FlightAware's public flight page (`WebFetch`, or a computerUse Subagent when the page needs a browser), checking more often as departure nears.

- The optional fare job, `flight-price-<goal-slug>`, requires Duffel to be returned by `GetDynamicTools` before reading its docs or scheduling any calls. If it is unavailable or the lookup fails, continue with status monitoring and record the fare-coverage limitation in the trip's monitoring activity. Explain the limitation in a live conversation; background reconciliation records it without messaging the user.

- When Duffel is available, create the fare job only when the paid total, currency and fare terms are known, using its fare-check guide under **When available**. Otherwise record the trip, run the status job, and ask a present user for the missing facts.

- Write the routine's instruction so it stands alone: the exact legs and booked baseline, the comparison and alert rules, deduplication, failure handling and stop conditions. Load `writing-routines` before choosing the trigger and connected accounts.

- Record the ids of the jobs that exist in `UpdateRoutineProgress` and read each job back with `UpdateRoutine` with action "get" after creating or updating it with `UpdateRoutine`.

## Decide what to tell the user

- Keep unchanged and below-threshold checks silent. Notify only for the alert conditions in the FlightAware and Duffel connector docs, or for routine updates the user explicitly asked for. A run tells the user with `PublishResultCard`; an unchanged check sets `UpdateRoutineProgress` quiet and finishes without a card.

- Before each notice, persist its stable fingerprint in `UpdateRoutineProgress` and add one concise activity with `UpdateRoutineProgress`, or `UpdateOpenItems` for an Open item. Never send or log the same fingerprint twice.

- A failed read is not evidence that nothing changed. After three consecutive expected failures from one source, add one activity saying that source's coverage is degraded.

- When sources disagree, verify before calling a flight cancelled, following the cancellation rules in the FlightAware connector docs.

- Monitoring never authorizes changing, cancelling or rebooking a ticket, contacting a provider, accepting terms or spending money.

## Update and stop

- Apply a validated amendment or rebooking to the same owner. Update the current facts, keep the as-booked baseline, clear a pending fare candidate the change invalidates and add one activity. Compare provider timestamps so an older confirmation never undoes a newer amendment.

- When a cancellation is confirmed with no replacement, or the final leg lands, end the routine with `UpdateRoutine` with action "delete"; for an Open item, close it with `UpdateOpenItems`, which stops the routines that name it.

- Stop the fare job earlier when the useful change or cancellation window closes. Remove either job when the user asks to stop, and check `UpdateRoutine` with action "get" when a promised update is missing.

## Available connectors

Atlas can't do this step yet: a flight-status feed
- FlightAware (missing) for live status, delays, gates and positions, and the status job.

- Gmail (the `using-google` skill) for the booking confirmation and airline notices.

- Outlook Mail (the `using-microsoft` skill) for the booking confirmation and airline notices.

- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills.

- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

### When available

- Confirm availability with `GetDynamicTools` before reading these connector docs or scheduling their commands. Availability can depend on the user's country.

- Duffel (missing) for the daily fare check (missing) on a booked trip. It does not report flight status. Copy the guide's availability check and refusal handling into the fare job so each run checks before calling Duffel.

## Websites

- Use a computerUse Subagent through Task to confirm a change on the operating airline's flight-status page or the airport's departures and arrivals board. These carry gate and rebooking details first, in every country.

- [Flightradar24](https://www.flightradar24.com/) shows where the aircraft is. Its map position does not confirm boarding, gate or departure instructions.

## Alternatives for better results

- When a delay threatens a connection, look up the airline's next departures on the route so the user has options ready.

- For a pickup, offer landing and arrival-gate updates, since a final landing is otherwise silent.
