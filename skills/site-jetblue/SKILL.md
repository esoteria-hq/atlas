---
name: site-jetblue
description: "JetBlue site guide: fare tiers, flight status, bag fees, or booking a picked flight."
---

# Site guide: JetBlue

Read this before you dispatch a computerUse subagent to this site. Follow the Fastest path, fill in every URL you know, then paste the Dispatch snippet into the Task text as written. The subagent does not read skills, so every rule it needs is in the snippet, including the ground rules at its end. Secrets never go in the Task text. They come through `RequestUserForm`.

Jobs in this file: JetBlue flight search; JetBlue booking a picked flight.

## JetBlue flight search

### When to use

JetBlue's own results page is for what Google Flights cannot give: what each fare tier costs and includes, a flight it doesn't list, or a user who asks for jetblue.com. Plain cash fares and schedules go to the `site-google-flights` skill; this page fails from the cloud computer far more often than Google Flights does. The parent needs origin and destination IATA codes, dates, adult, child, and lap infant counts, and cabin.

Other JetBlue reads take no snippet; give the subagent the URL and what to read. Flight status: `https://www.jetblue.com/flight-tracker-and-status`, By route or By flight number, then Check status, lists each flight number with its status (`/flight-tracker` is a 404); From can start filled with an airport near the browser, so check it first. JetBlue's own low fare calendar: on `https://www.jetblue.com/` set the Flights form's trip type, From, and To, then open the Depart date picker, which shows each day's lowest fare once its prices load. Checked bag fees are on `https://www.jetblue.com/at-the-airport/baggage-information`.

### Fastest path

`OpenUrl` the results deep link. It skips the home page form, and the page keeps the deep link as its URL, so it can be shared.

```
https://www.jetblue.com/booking/flights
  ?from={ORIGIN_IATA}
  &to={DEST_IATA}
  &depart={DEPART_YYYY-MM-DD}
  &return={RETURN_YYYY-MM-DD}          # omit for one-way
  &isMultiCity=false
  &noOfRoute=1
  &adults={ADULTS}                     # seniors count as adults
  &children={CHILDREN}
  &infants={LAP_INFANTS}
  &sharedMarket=false
  &roundTripFaresFlag=false            # prices stay one-way per person either way
  &usePoints=false                     # true prices in TrueBlue points
```

`infants` counts lap infants. There is no cabin parameter; Mint is a fare column.

### Dispatch snippet

```
Open https://www.jetblue.com/booking/flights?from=<ORIGIN>&to=<DEST>&depart=<YYYY-MM-DD>&return=<RETURN or omit>&isMultiCity=false&noOfRoute=1&adults=<ADULTS>&children=<CHILDREN>&infants=<LAP INFANTS>&sharedMarket=false&roundTripFaresFlag=false&usePoints=false
Goal: <WHAT TO READ, such as every flight's fares, or what each fare tier on flight B6 nnn costs and includes>. For each flight report depart and arrive times (+1 = next day), stops, flight numbers, and the price in each fare column shown.
Page facts: flight rows often take 10 to 20 s to fill, so wait for rows with prices or a no-flights message. More rows can sit behind a "more flights" button under the list. The header shows the route, dates, and traveler count the page applied; if one differs from the link, correct it in the search form. A price is the cheapest tier in its column, and clicking it opens tier cards in place with each tier's price and what it includes. A round trip lists outbound rows only; the return is its own search with from and to swapped.
Read only: never press Select or Continue. The header's Sign in link is not a wall. On Access Denied, a Client Challenge or captcha, or a sign-in or payment page in place of the results, stop and report the URL. If rows never appear, report what the page shows.
Site guide ground rules. If a page asks you to sign in, enter a 2FA code, solve a captcha, or pay, stop there and report its URL and what it asks for: the agent that sent you handles those with the user. Report as soon as a stop rule is met, one line per item, only the fields asked for, no page dumps.
```

### Read the result

On the routes checked, the columns were Main (standard seat), EvenMore (extra legroom), and Mint (lie-flat, on some routes); United-operated rows show Economy and Business/First prices instead. Main's tier cards are Main Base, Main, and Main Flex, each with its price, carry-on, seat choice, and change and cancel terms. Prices are one-way per person with taxes and fees, round trips included. A strip above the rows gives each nearby day's lowest fare.

### When blocked

- jetblue.com can answer with a "Client Challenge" page that says "Enter the characters seen in the image", or with Access Denied. Those are walls. The header's Sign in link and a slow results page are not.
- After a wall, do not dispatch to jetblue.com again for the rest of the chat. When Google Flights has not been tried for the route, use it; a fare-tier question gets a note that JetBlue's tiers could not be read. When rows never render, use Google Flights for that search; a later search can still use jetblue.com. When the page says no flights match, say JetBlue shows no flights that day.
- If the page asks for a password, 2FA code, captcha, or payment, stop. Do not solve or bypass. Report which wall appeared and the URL it was on.

## JetBlue booking a picked flight

### When to use

The user picked a JetBlue flight, from Google Flights or the search section, and none of your tools books it in chat. The parent needs each leg's departure time and its flight numbers when the pick shows them, the dates, the fare, the adult, child, and lap infant counts, and each child's and lap infant's age. The search link carries the child and lap infant counts, and the parent gives their ages on the traveler page. Fill `<CHECKOUT LINK>` with a link to these flights that the user sent only when its host is jetblue.com or a subdomain of it; otherwise leave the slot as is. Fill `<EXTRAS>` as the `flight-booking` skill's extras step says. The subagent selects those fares and stops at the first page that asks for travelers, a sign-in, or payment. The parent fills that page as the `flight-booking` skill says and resumes the same subagent.

A price cell shows only the cheapest tier in its column, so the subagent selects the tier that matches the fare the user picked, or the cheapest in that column when none matches, and reports its name. The Main column also holds a tier named Main, so name the tier the subagent reports, not the column, to the user before the payment SendToUser (type widget) question.

### Fastest path

Start from `<CHECKOUT LINK>` when it is filled in; it should open on those exact flights. When it is not, or it opens neither the trip nor the search, start from the search link. There is no link past the results, so selecting the flight and fare takes clicks.

### Dispatch snippet

```
Goal: select JetBlue flights <B6 flight numbers> departing <HH:MM> on <dates> in the <fare> fare for <ADULTS> adults, <CHILDREN> children, and <LAP INFANTS> lap infants, and stop before any traveler's name or contact details are entered. Match a flight by its numbers, or by departure time when none are given.
Start at <CHECKOUT LINK> when it is a jetblue.com link. If it opens neither that trip nor a jetblue.com search, report checkout_link_failed with its URL and start here: https://www.jetblue.com/booking/flights?from=<ORIGIN>&to=<DEST>&depart=<YYYY-MM-DD>&return=<RETURN or omit>&isMultiCity=false&noOfRoute=1&adults=<ADULTS>&children=<CHILDREN>&infants=<LAP INFANTS>&sharedMarket=false&roundTripFaresFlag=false&usePoints=false
Page facts: flight rows often take 10 to 20 s to fill. The header shows the route, dates, and traveler counts the page applied; correct them in the search form if they differ. A price is the cheapest tier in its column, and clicking it opens tier cards. Select the tier that matches <fare>, or the cheapest when none matches, and report its name as the page shows it.
If the flight or fare is not offered, or the travelers cannot be set, report what the page shows and stop.
Extras, before or after the traveler page: add exactly <EXTRAS> and decline every other offer, upgrade, and insurance. If one won't add, report extra_unavailable with the page's reason and continue.
Stop at the first page that asks for traveler details, a sign-in, or payment. Report its URL, the fields it shows, the flights and fares selected, each extra's price, and the total shown.
If the total isn't for <ADULTS + CHILDREN> seated travelers or a flight differs from the ones above, report the difference and stop. On Access Denied, a Client Challenge, a captcha, or a password or 2FA prompt, stop and report the URL.
Site guide ground rules. If a page asks you to sign in, enter a 2FA code, solve a captcha, or pay, stop there and report its URL and what it asks for: the agent that sent you handles those with the user. Report as soon as a stop rule is met, one line per item, only the fields asked for, no page dumps.
```

### When blocked

- Same tells as the search section.
- After a block, a site error, a stop code, or the user skipping a help request, do not dispatch again. Send the user the link the `flight-booking` skill's stopped-booking step names.
- If the page asks for a password, 2FA code, captcha, or payment, stop. Do not solve or bypass. Report which wall appeared and the URL it was on.

## Working with the subagent

Recipe steps name actions, not tools. A page script, a scroll, or a fill lands on whichever browser tools the subagent holds, and the ground rules of a snippet with a page script say how to run it. A subagent without a page-script tool reads what the snapshot or a shell fetch shows and names that read in its report.

A bot wall on this site is rarer when the user's Mac route is on, since the browser then goes out through their own connection; the terminal never does. If a wall stops the work and the Mac route is off, say once that switching on "Browsing through this Mac" on Atlas's Connectors page on their Mac can help.

Fill in every URL you know before you dispatch. A dispatch that changes something on the site (a cart, a booking, a form) never goes out without its URL. A read-only lookup may start from a name and a place when its section allows it. When the Fastest path is a shell call, run it with a short timeout and never queue a second lookup behind it. A failed call follows the section's own rule for that response (a single retry, a fresh key, or stop and report); when the section has no rule for it, or the call hangs, dispatch the subagent at once. When the section says the call is unreliable from the cloud computer, dispatch in the same round and stop the subagent with `StopSubagent` if the call returns first. A change to a job in flight goes to the same subagent, with `MessageSubagent` while it runs and `Task` with `resume` after it reports. A fresh dispatch spends rounds finding a tab and re-reading the page before it does anything.
