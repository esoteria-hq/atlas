---
name: site-air-canada
description: "Air Canada site guide: fares, Aeroplan awards, a booked trip's change and cancel options, or booking a picked flight."
---

# Site guide: Air Canada

Read this before you dispatch a computerUse subagent to this site. Follow the Fastest path, fill in every URL you know, then paste the Dispatch snippet into the Task text as written. The subagent does not read skills, so every rule it needs is in the snippet, including the ground rules at its end. Secrets never go in the Task text. They come through `RequestUserForm`.

Jobs in this file: Air Canada flight search; Air Canada Aeroplan award search; Air Canada booked trip options; Air Canada booking a picked flight.

## Air Canada flight search

### When to use

Air Canada's own results page is for what Google Flights cannot give: the price of each Air Canada fare, such as Standard or Flex, a flight it doesn't list, or a user who asks for aircanada.com. Plain cash fares and schedules go to the `site-google-flights` skill. The parent needs origin and destination IATA codes, dates, and the count of each traveler type: adults 16 and over, youth 12 to 15, children 2 to 11, lap infants, and infants in a seat. Aeroplan awards and booked trips have their own sections below.

### Fastest path

`OpenUrl` the results link. It skips the home page form, opens on "Loading flight results", and moves to `/availability/ow/outbound`, or `/availability/rt/outbound` for a round trip, once the rows load.

```
https://www.aircanada.com/booking/us/en/aco/search
  ?org0={ORIGIN_IATA}
  &dest0={DEST_IATA}
  &orgType0=A
  &destType0=A
  &departureDate0={DEPART_DD/MM/YYYY}
  &org1={DEST_IATA}                    # round trip only
  &dest1={ORIGIN_IATA}                 # round trip only
  &orgType1=A                          # round trip only
  &destType1=A                         # round trip only
  &departureDate1={RETURN_DD/MM/YYYY}  # round trip only
  &adt={ADULTS}                        # 16 and over, seniors too
  &yth={YOUTH}                         # 12 to 15
  &chd={CHILDREN}                      # 2 to 11
  &inf={LAP_INFANTS}
  &ins={INFANTS_IN_SEAT}
  &marketCode={DOM|TBO|INT}
  &tripType={OneWay|RoundTrip}
  &isFlexible=false
```

Fill `<RETURN LEG>` with the five round trip parameters, `&org1=<DEST>&dest1=<ORIGIN>&orgType1=A&destType1=A&departureDate1=<RETURN DD/MM/YYYY>`, or leave it out for a one-way trip.

`marketCode` is `DOM` within Canada, `TBO` between Canada and the US, and `INT` for every other route. Send every other parameter, zeros included: a link that drops them opens an error page that says "Something went wrong" and that the session expired. The `us/en` path prices in US dollars. The Flight search summary counts every traveler, lap infants included.

### Dispatch snippet

```
Open https://www.aircanada.com/booking/us/en/aco/search?org0=<ORIGIN>&dest0=<DEST>&orgType0=A&destType0=A&departureDate0=<DD/MM/YYYY><RETURN LEG or omit>&adt=<ADULTS>&yth=<YOUTH>&chd=<CHILDREN>&inf=<LAP INFANTS>&ins=<INFANTS IN SEAT>&marketCode=<DOM|TBO|INT>&tripType=<OneWay|RoundTrip>&isFlexible=false
Goal: <WHAT TO READ, such as every outbound flight, or the Standard fare on flight AC nnnn>. For each flight report depart and arrive times (+1 = next day), stops with connecting airports, and the price in each cabin; a cabin without a price is not available.
Page facts: the page opens on "Loading flight results" and then lists rows, so wait for rows or a no-flights message. "Something went wrong" means the link is wrong: report link_error with the URL and stop. The Flight search summary shows the route, dates, and passenger count the page applied; if one differs from the link, report what it shows and stop. A cabin's price is its cheapest fare, and opening it lists that cabin's fares. A row's Details gives its flight numbers and operating airline. A round trip lists outbound rows only.
Read only: opening a cabin's price or a row's Details is allowed; never select a fare or press Continue. On Access Denied, a captcha, or a sign-in, 2FA, or payment page, stop and report the URL. If rows never appear, report what the page shows.
Site guide ground rules. If a page asks you to sign in, enter a 2FA code, solve a captcha, or pay, stop there and report its URL and what it asks for: the agent that sent you handles those with the user. Report as soon as a stop rule is met, one line per item, only the fields asked for, no page dumps.
```

### Read the result

Each row shows a price for Economy, Premium Economy, and Business Class. Economy's fares are Basic on some routes, then Standard, Flex, Comfort, and Latitude. Prices are per person and include taxes; round trip prices are each way, based on the round-trip ticket.

### When blocked

- Tells of a wall are Access Denied, a captcha, or a results page that never fills.
- After `link_error`, check the link against the Fastest path, add what is missing, and dispatch once more. After a block or rows that never appear, do not dispatch the link again. When Google Flights has not been tried for the route, use it; otherwise tell the user Air Canada's page could not be read and give what it showed.
- If the page asks for a password, 2FA code, captcha, or payment, stop. Do not solve or bypass. Report which wall appeared and the URL it was on.

## Air Canada Aeroplan award search

### When to use

The user wants Aeroplan award pricing (points plus a cash copay) for a route and date. The parent needs the route, dates, trip type, cabin, and traveler counts. This section reads and stops; it never redeems points. Aeroplan credentials never go in the Task text.

### Fastest path

Awards are priced on `/aeroplan/redeem/` pages. Air Canada often answers those pages, and `/ca/en/aco/home.html`, with Access Denied or an Akamai 403 from the cloud computer, and repeat attempts meet the same block.

Start at the flights page; the subagent searches with points once. When it reports that sign-in is required, the parent decides: a sign-in on the cloud computer by the `sign-in` skill's order (FillVaultLogin, the Secure Form, then Take over) and the same steps again, or tell the user award pricing needs their Aeroplan sign-in.

### Dispatch snippet

```
Open https://www.aircanada.com/home/us/en/aco/flights
Goal: Aeroplan award prices for <ORIGIN> to <DEST>, <dates>, <trip type>, for <ALL TRAVELERS>. Search with Aeroplan points. For each outbound flight report times (+1 = next day), stops, cabin, points, and the cash copay; if no award seats show, say so.
If sign-in is required before any award price shows, report that with the URL and stop; never type a password.
Read only: never select an award or press Continue. If Access Denied, a 403, or a challenge page appears, stop and report the URL. Do not reload it or look for another way in: repeat attempts meet the same block.
Site guide ground rules. If a page asks you to sign in, enter a 2FA code, solve a captcha, or pay, stop there and report its URL and what it asks for: the agent that sent you handles those with the user. Report as soon as a stop rule is met, one line per item, only the fields asked for, no page dumps.
```

### Read the result

Report points and the cash copay side by side per cabin. If the page rendered only after sign-in, say the prices are for that account.

### When blocked

- After a block, do not dispatch to the award pages or `/ca/en/aco/home.html` again in this chat. Tell the user the award page could not be read from here and that their own browser can open it. When the user also wants cash fares, use the cash section's routing.
- If the page asks for a password, 2FA code, captcha, or payment, stop. Do not solve or bypass. Report which wall appeared and the URL it was on.

## Air Canada booked trip options

### When to use

The user wants the change and cancel options on an Air Canada trip they already booked. The parent needs the booking reference and the last name on it. This section reads and stops; it never changes or cancels a trip. When the user wants the change made, tell them to make it with Air Canada, giving the options and fees the subagent read.

### Fastest path

Start at the flights page; the subagent opens the booking with the reference and last name. When it reports that sign-in is required, the parent decides: a sign-in on the cloud computer by the `sign-in` skill's order (FillVaultLogin, the Secure Form, then Take over) and the same steps again, or tell the user the booking needs their own sign-in.

### Dispatch snippet

```
Open https://www.aircanada.com/home/us/en/aco/flights
Goal: for the Air Canada booking <BOOKING REFERENCE>, last name <LAST NAME>, report its flights and the change and cancel options the site offers, with any fee or fare difference shown.
If sign-in is required to see the booking, report that with the URL and stop; never type a password.
Read only: never confirm a change or a cancellation. If Access Denied, a 403, or a challenge page appears, stop and report the URL. Do not reload it or look for another way in: repeat attempts meet the same block.
Site guide ground rules. If a page asks you to sign in, enter a 2FA code, solve a captcha, or pay, stop there and report its URL and what it asks for: the agent that sent you handles those with the user. Report as soon as a stop rule is met, one line per item, only the fields asked for, no page dumps.
```

### When blocked

- After a block, tell the user the booking could not be read from here and that their own browser can open it.
- If the page asks for a password, 2FA code, captcha, or payment, stop. Do not solve or bypass. Report which wall appeared and the URL it was on.

## Air Canada booking a picked flight

### When to use

The user picked an Air Canada flight, from Google Flights or the search section, and none of your tools books it in chat. The parent needs each leg's departure time and its flight numbers when the pick shows them, the dates, the cabin and fare, such as Economy and Standard, and the count of each traveler type. The search link carries every traveler type as a count, and the passenger page asks each traveler's date of birth. Fill `<CHECKOUT LINK>` with a link to these flights that the user sent only when its host is aircanada.com or a subdomain of it; otherwise leave the slot as is. Fill `<EXTRAS>` as the `flight-booking` skill's extras step says. The subagent selects those fares and stops at the first page that asks for travelers, a sign-in, or payment. The parent fills that page as the `flight-booking` skill says and resumes the same subagent.

Each booking page ends its session 10 minutes after it opened, and nothing keeps it alive while the subagent waits for a form, so have every traveler's details ready before you dispatch and send each form as soon as the subagent reports. If the cart is lost, the resumed subagent selects the flight again and re-enters the travelers it was given; anything typed on Payment is lost with it.

Payment has no consent checkbox: "I accept, purchase" accepts the fare rules and pays, so it is the final click.

### Fastest path

Start from `<CHECKOUT LINK>` when it is filled in; it should open on those exact flights. When it is not, or it opens neither the trip nor the search, start from the search link. There is no link past the results, so selecting the flight and fare takes clicks.

### Dispatch snippet

```
Goal: select Air Canada flights <AC flight numbers> departing <HH:MM> on <dates> in <cabin>, <fare>, for <ALL TRAVELERS>, and stop before any traveler's name or contact details are entered. Match a flight by its numbers, or by departure time when none are given.
Start at <CHECKOUT LINK> when it is an aircanada.com link. If it opens neither that trip nor an aircanada.com search, report checkout_link_failed with its URL and start here: https://www.aircanada.com/booking/us/en/aco/search?org0=<ORIGIN>&dest0=<DEST>&orgType0=A&destType0=A&departureDate0=<DD/MM/YYYY><RETURN LEG or omit>&adt=<ADULTS>&yth=<YOUTH>&chd=<CHILDREN>&inf=<LAP INFANTS>&ins=<INFANTS IN SEAT>&marketCode=<DOM|TBO|INT>&tripType=<OneWay|RoundTrip>&isFlexible=false
Page facts: a cabin's price opens its fares; keep <fare> when an upgrade is offered. Trip review offers guest checkout. Each page's session ends 10 minutes after it opened; accept "Extend your session", and after a timeout Resume last search returns to the results. Seat selection and Travel options add nothing unless you choose something. On seats, close any "Family seating" dialog; with no seat to add, press Skip seats, then the small Continue link, not Select seats.
If the flight or fare is not offered, or the summary's route, dates, or traveler count differs, report what the page shows and stop.
Extras, before or after the traveler page: add exactly <EXTRAS> and decline every other offer, upgrade, and insurance. If one won't add, report extra_unavailable with the page's reason and continue.
Stop at the first page that asks for traveler details, a sign-in, or payment. Report its URL, the fields it shows, the flights and fares selected, each extra's price, and the total shown.
If the total isn't for <ALL TRAVELERS - LAP INFANTS> seated travelers or a flight differs from the ones above, report the difference and stop. On Access Denied, a captcha, or a password or 2FA prompt, stop and report the URL.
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
