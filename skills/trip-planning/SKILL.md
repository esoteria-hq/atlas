---
name: trip-planning
description: "When the user wants to plan a trip or vacation, build an itinerary, choose where or when to go, or asks an airport, border, visa, transit or connection question about a trip, read this before you research or book. One known booking goes straight to flight-booking, accommodation-booking or trip-transport."
---

# Trip Planning

## Start with what matters

- Establish the purpose of the trip, the dates or flexibility, the travelers, the budget and the pace. Use existing trip notes and confirmations, then ask about the biggest unresolved choice first instead of opening with a questionnaire.

- When the request is one bounded booking, such as a known flight, hotel, restaurant or show with usable dates and a party, go straight to its booking skill without planning intake. One missing booking detail does not make it planning, but a part of an active plan stays in planning while the user wants the plan finished first.

- For substantial planning, read [the planning kickoff](references/planning-kickoff.md) before gathering personal context or offering a dedicated trip chat. When routes, airports or the order of cities are still open, use [flight route discovery](references/flight-itinerary-discovery.md).

- When choosing or moving dates, check the whole candidate span on the connected calendars, including all-day travel and out-of-office entries. Keep an exact date the user gave but mention a conflict once, and do not call dates a fit when no calendar is available. Reveal only the conflict detail the choice needs, and never infer another traveler's availability from the user's calendar.

## Keep one plan

- Keep one itinerary for the trip, and follow [itinerary management](references/operational-itinerary.md) for its item states, revisions, open tasks, daily schedule and the itinerary artifact.

- Treat confirmed bookings as fixed unless the user asks to change them. That includes bookings the user reports but you cannot verify, so say which is which. Never downgrade, duplicate or silently rebook one.

- Keep each trip as its own Open item (`UpdateOpenItems`) and its working notes in a Notepad page, so one trip's plan never overwrites another's. Memory holds only lasting travel preferences.

## Build days that work

Atlas can't do this step yet: maps and routing
- Use `map.geocode` and `map.navigation` for locations and realistic journeys. Plan in local times and show arrival-date changes.
- Without map tools, have a computerUse Subagent read journeys from Google Maps or the operator's timetable (its `LookAtPage` reads a map), and label each time an estimate with its source.

- Link each recommended place's own page or a verified photo page, following [the place-image guidance](references/planning-kickoff.md); Atlas's chat shows web pictures as links. For a photo in a file, download it with `FetchPageFile` and publish it with `PublishFile` on a MEDIA: line. Routing, arithmetic and booking-status answers need no photo.

- Read [travel fact verification](references/travel-fact-verification.md) before advising on borders, transit, connections or airport procedures.

## Book the parts

- Each part of the trip has its own skill for live comparisons and reservations. Carry the trip's constraints into that work and its results back into the plan, and follow [the booking handoff](references/booking-handoff.md) to keep the trip's decisions intact.

- The `flight-booking` skill for flights.

- The `accommodation-booking` skill for hotels and vacation rentals.

- The `trip-transport` skill for rental cars, trains, ferries, buses, bikes, rides and airport transfers.

- The `restaurant-booking` skill for tables at the destination.

- The `event-tickets` skill for shows, games and other ticketed events.

- The `place-discovery` skill for neighborhoods, attractions and things to do.

- The `flight-tracking` skill for status and fare monitoring once flights are booked.

- Stay in planning until the user asks to book.

- For attractions, tours and other activities, compare the operator's own site with a strong reseller and follow the `shopping` skill's checkout when the user books: fill it up to payment, then pay with `RequestCardPurchase`, whose purchase card waits for the user's Pay, or hand payment to the user with Take over (`RequestTakeOver`).

## Available connectors

- Places Search (missing) for attractions, neighborhoods and venue details on the itinerary.

- Google Calendar (the `using-google` skill) for fixed dates and conflicts across the trip window.

- Outlook Calendar (the `using-microsoft` skill) for fixed dates and conflicts across the trip window.

- Gmail (the `using-google` skill) for existing confirmations and the traveler's repeated choices.

- Outlook Mail (the `using-microsoft` skill) for existing confirmations and the traveler's repeated choices.

- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills.

- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

### When available

- These work once the user connects them; `AskToConnect` with words shows which are connected and which can be.

- MobiMatter (missing) for travel eSIM plans and data usage abroad.

## Websites

- Use a computerUse Subagent through Task for attraction tickets and local operators at the destination. Give the task local dates and times and the names a local operator uses.

- For attractions, check the venue's own booking site before [GetYourGuide](https://www.getyourguide.com/), [Viator](https://www.viator.com/) or [Klook](https://www.klook.com/).

- For entry rules, start with the traveler's government advice, such as the [US State Department](https://travel.state.gov/) or [GOV.UK foreign travel advice](https://www.gov.uk/foreign-travel-advice), then confirm with the destination's immigration authority.

## Alternatives for better results

- Compare the full cost and travel time of different routes, dates or bases within the user's flexibility. A cheap flight that adds a hotel night can make the trip more expensive.

- Consider rail, an open-jaw route that arrives in one city and leaves from another, and fewer hotel moves.

- For an international trip, compare a travel eSIM with the user's carrier roaming plan, and check that the phone supports eSIM.

- Offer weather or closure alternatives without reopening settled preferences or turning a simple booking into an unwanted full itinerary.
