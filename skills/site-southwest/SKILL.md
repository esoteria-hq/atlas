---
name: site-southwest
description: "Southwest site guide: fares or itineraries, or booking a picked flight, not check-in or changes."
---

# Site guide: Southwest

Read this before you dispatch a computerUse subagent to this site. Follow the Fastest path, fill in every URL you know, then paste the Dispatch snippet into the Task text as written. The subagent does not read skills, so every rule it needs is in the snippet, including the ground rules at its end. Secrets never go in the Task text. They come through `RequestUserForm`.

Jobs in this file: Southwest Airlines flight search; Southwest booking a picked flight.

## Southwest Airlines flight search

### When to use

The user wants Southwest fares, which no OTA, meta search, or GDS carries. The parent needs origin and destination IATA codes that Southwest serves, dates, adult and senior counts, and dollars or points. The user gets each itinerary's flight numbers, routing, times, duration, stops, and the four fare columns, or a month grid of cheapest days.

### Fastest path

`OpenUrl` the deep link. `/air/booking/select.html` 301 redirects to `/air/booking/select-depart.html` with all params unchanged, and the app then forwards to the booking form at `/air/booking/?...&validate=true`, prefilled from the params. Expect the form, not a results grid. Press "Search flights" once and wait for fare rows. For fares, search each direction as a one way: round-trip results show the return rows only after an outbound fare is selected.

```
https://www.southwest.com/air/booking/select.html
    ?originationAirportCode=DAL
    &destinationAirportCode=LAS
    &departureDate=2026-10-14
    &returnDate=2026-10-17
    &tripType=roundtrip                  // or "oneway" (no &returnDate)
    &adultPassengersCount=1              // 1-8
    &seniorPassengersCount=0             // 65+; counts toward total (max 8)
    &passengerType=ADULT                 // primary passenger pricing class
    &fareType=USD                        // "USD" (dollars) or "POINTS"
    &promoCode=                          // optional, leave empty for none
    &int=HOMEQBOMAIR                     // internal tracking; safe to omit
```

Worked example.

```
https://www.southwest.com/air/booking/select.html?originationAirportCode=DAL&destinationAirportCode=LAS&departureDate=2026-10-14&returnDate=2026-10-17&tripType=roundtrip&adultPassengersCount=1&fareType=USD&passengerType=ADULT
```

Dates are `YYYY-MM-DD`, local to the origin airport. `adult + senior` is at most 8. Send `fareType=USD`, not `DOLLARS`. Children (2 to 11) and lap infants are not URL params and need the form path. Southwest does not sell true multi city; run one ways in sequence.

The fare columns are Choice Extra, Choice Preferred, Choice, and Basic. Wanna Get Away, Anytime, and Business Select no longer appear on the page, so never wait for them.

Low Fare Calendar deep link (trailing slash; `/air/low-fare-calendar.html` returns 404). No dates, the calendar picks its own anchor month.

Use it when the form path is unusable or the grid stays empty.

```
https://www.southwest.com/air/low-fare-calendar/?originationAirportCode=DAL&destinationAirportCode=LAS&tripType=roundtrip&adultPassengersCount=1&fareType=USD&passengerType=ADULT
```

Airport resolution when given a city name. The station list is in the JS bundle at `https://www.southwest.com/swa-ui/bootstrap/air-booking-v2/1/data.js`, served as plain JavaScript (722 KB, `application/x-javascript`, observed 2026-09-10 off a test computer). It is not base64, so do not pipe it through `base64 -d`. In the cloud computer's shell run `curl -s https://www.southwest.com/swa-ui/bootstrap/air-booking-v2/1/data.js` and grep for `"emailDisplayName":"…","cityServed":"…","stationName":"…","id":"XYZ"` records, for example `"emailDisplayName":"Dallas (Love)","cityServed":"Dallas","stationName":"Dallas (Love Field)","id":"DAL"`. In earlier testing this fetch was only proven through a residential proxy; it returned 200 from a residential IP without one on 2026-09-10 and is not yet verified on a cloud computer. Southwest serves DAL, not DFW, and does not serve JFK.

### Dispatch snippet

```
Open https://www.southwest.com/air/booking/select.html?originationAirportCode=<ORIG>&destinationAirportCode=<DEST>&departureDate=<YYYY-MM-DD>&tripType=oneway&adultPassengersCount=<N>&seniorPassengersCount=0&fareType=<USD|POINTS>&passengerType=ADULT
It lands on the prefilled booking form (URL ends in validate=true). Dismiss a cookie banner if one covers the form. Check the form shows <ORIG>, <DEST> and the date, then press "Search flights" once. If fare rows render directly instead, skip the form.
An error dialog over the form is the site's general error, not a block: close it, fill the form by hand once, and search once. If it shows again, report site_error with the URL.
Wait until flight rows with dollar or points prices appear (up to 10 s), then snapshot. The fare families are Choice Extra, Choice Preferred, Choice, Basic; read the column order off the page header. There is no "Wanna Get Away" button any more; do not wait for one.
For each outbound row read flight numbers, routing, depart and arrive times, duration, stops, and the four fares (an "Unavailable" cell is sold out).
For a round trip, search the return as a second one way, <DEST> to <ORIG> on the return date, and read its rows the same way.
If the grid stays empty after the wait, reload the page once and wait again. If it is still empty, report empty_grid with the URL and stop.
Return one table per direction plus one screenshot path. Read only. Never click Continue or a fare Select.
If you see Access Denied, a captcha, sign-in or password, 2FA, or payment wall, stop and report the URL.
Site guide ground rules. If a page asks you to sign in, enter a 2FA code, solve a captcha, or pay, stop there and report its URL and what it asks for: the agent that sent you handles those with the user. Report as soon as a stop rule is met, one line per item, only the fields asked for, no page dumps.
```

### Read the result

Each outbound row exposes. Flight numbers as 4 digit numerics, joined by `/` on connections (`1234 / 5678`). Routing like "DAL → LAS" or "DAL → HOU → LAS". Depart and arrive local times like `6:00 AM`. Aircraft when shown, always `Boeing 737-700`, `Boeing 737-800`, or `Boeing 737 MAX 8`. Total duration `Xh Ym`. Stops as "Nonstop", "1 stop in HOU", "2 stops in HOU, MCO". Layover as `Xh Ym layover in <CITY>`. "On-time performance: 78%" when shown. Four fare columns `Choice Extra` / `Choice Preferred` / `Choice` / `Basic` (read the column order off the page header); in points mode a cell shows points plus `+ $5.60`. A cell rendered "Unavailable" is `sold_out: true`; a row with fewer than four cells is `not_offered: true` for the missing one.

Low Fare Calendar. Each day cell renders the lowest fare for an outbound that day (round trip pricing assumes a 3 night return). Read the price and the cell's `data-` attribute or aria label once the first price cell renders.

### When blocked

- Akamai Bot Manager fronts the site. Tells. An Access Denied page with a `Reference #` number, or the form not moving on after a search.
- An error dialog over the booking form, empty or half filled, is the site's general error, not a block. Close it, fill the form by hand once, and search once. Only a second dialog is `site_error`.
- Retry once, then report `anti_bot_block` or `site_error` with the reference.
- Landing on the booking form is the normal path, not a block.
- Empty grid (`empty_grid` from the subagent, or no fare rows after the wait and one reload). Do not dispatch the deep link again. Open the Low Fare Calendar deep link for the same route and read the cheapest days; if the calendar also stays empty, tell the user Southwest did not render fares. Google Flights can show other airlines on the route, not Southwest's prices.
- All `/api/air-booking/v1/*` and `/api/content/v1/*` routes return Akamai 403 to cookieless calls. Do not replay them from the shell.
- "We couldn't find any flights" on a route Southwest does not serve is `route_not_served`, not a block.
- Check both codes against the station list.
- If the page asks for a password, 2FA code, captcha, or payment, stop. Do not solve or bypass. Report which wall appeared and the URL it was on.

## Southwest booking a picked flight

### When to use

The user picked a Southwest flight, from Google Flights or the search section, and none of your tools books it in chat. The parent needs the flight numbers and departure time of each leg, the dates, the fare column, dollars or points as the user picked, the adult and senior counts, and each child's or lap infant's age. Children and lap infants are not URL params, so the subagent adds them in the form's passenger selector. Fill `<CHECKOUT LINK>` with a link to these flights that the user sent only when its host is southwest.com or a subdomain of it; otherwise leave the slot as is. Fill `<EXTRAS>` as the `flight-booking` skill's extras step says. The subagent selects those fares and stops at the first page that asks for travelers, a sign-in, or payment. The parent fills that page as the `flight-booking` skill says and resumes the same subagent.

### Fastest path

Start from `<CHECKOUT LINK>` when it is filled in; it should open on those exact flights. When it is not filled in, or opens neither a trip summary nor the search page, start from the booking search link with the route, dates, trip type, and adult and senior counts, and press "Search flights" once. Selecting the fare then takes clicks on the fare grid.

### Dispatch snippet

```
If <CHECKOUT LINK> is a southwest.com link, open it and dismiss any cookie banner. On a trip summary with flights <numbers> and their <fare column> fares already selected, click Continue and go to the Extras line below. On a southwest.com search form or results, stay there and skip the Open line. On anything else, also report checkout_link_failed with its URL.
Open https://www.southwest.com/air/booking/select.html?originationAirportCode=<ORIG>&destinationAirportCode=<DEST>&departureDate=<YYYY-MM-DD>&returnDate=<YYYY-MM-DD or omit>&tripType=<roundtrip|oneway>&adultPassengersCount=<ADULTS>&seniorPassengersCount=<SENIORS>&fareType=<USD|POINTS>&passengerType=ADULT
Close any cookie banner; check the form shows <ORIG>, <DEST> and the dates. If an error dialog covers it, close it and fill the form by hand once; a second is site_error. With <CHILDREN> or <LAP INFANTS> above 0, add them with their ages in the form's passenger selector; if it won't take them, report children_not_set with the URL and stop. Then press "Search flights" once and wait up to 10 s for fare rows.
Click the <fare column> fare on the outbound row by its flight number and time. On a round trip, do the same on the return row by its own flight and time once its rows show. If a row is missing or its <fare column> cell is Unavailable, report fare_not_available with the URL and stop. Then click Continue.
Extras, before or after the traveler page: add exactly <EXTRAS> and decline every other offer, upgrade, and insurance. If one won't add, report extra_unavailable with the page's reason and continue.
Stop at the first page that asks for traveler details, a sign-in, or payment. Report its URL, the fields it shows, the flights and fares selected, each extra's price, and the total shown, with one screenshot path.
If the total isn't for <ADULTS + SENIORS + CHILDREN> seated travelers or a flight differs from the ones above, report the difference and stop. If you see Access Denied, stop and report the URL.
Site guide ground rules. If a page asks you to sign in, enter a 2FA code, solve a captcha, or pay, stop there and report its URL and what it asks for: the agent that sent you handles those with the user. Report as soon as a stop rule is met, one line per item, only the fields asked for, no page dumps.
```

### When blocked

- Same Akamai tells as the search section.
- After a block, a site error, a stop code, or the user skipping a help request, do not dispatch again. Send the user the link the `flight-booking` skill's stopped-booking step names.
- If the page asks for a password, 2FA code, captcha, or payment, stop. Do not solve or bypass. Report which wall appeared and the URL it was on.

## Working with the subagent

Recipe steps name actions, not tools. A page script, a scroll, or a fill lands on whichever browser tools the subagent holds, and the ground rules of a snippet with a page script say how to run it. A subagent without a page-script tool reads what the snapshot or a shell fetch shows and names that read in its report.

A bot wall on this site is rarer when the user's Mac route is on, since the browser then goes out through their own connection; the terminal never does. If a wall stops the work and the Mac route is off, say once that switching on "Browsing through this Mac" on Atlas's Connectors page on their Mac can help.

Fill in every URL you know before you dispatch. A dispatch that changes something on the site (a cart, a booking, a form) never goes out without its URL. A read-only lookup may start from a name and a place when its section allows it. When the Fastest path is a shell call, run it with a short timeout and never queue a second lookup behind it. A failed call follows the section's own rule for that response (a single retry, a fresh key, or stop and report); when the section has no rule for it, or the call hangs, dispatch the subagent at once. When the section says the call is unreliable from the cloud computer, dispatch in the same round and stop the subagent with `StopSubagent` if the call returns first. A change to a job in flight goes to the same subagent, with `MessageSubagent` while it runs and `Task` with `resume` after it reports. A fresh dispatch spends rounds finding a tab and re-reading the page before it does anything.
