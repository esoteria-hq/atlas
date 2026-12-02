---
name: site-american-airlines
description: "American Airlines site guide: cash fares, AAdvantage awards, or booking a picked flight, not check-in."
---

# Site guide: American Airlines

Read this before you dispatch a computerUse subagent to this site. Follow the Fastest path, fill in every URL you know, then paste the Dispatch snippet into the Task text as written. The subagent does not read skills, so every rule it needs is in the snippet, including the ground rules at its end. Secrets never go in the Task text. They come through `RequestUserForm`.

Jobs in this file: American Airlines flight search; American Airlines award search; American Airlines booking a picked flight.

Akamai fronts aa.com, and its bot check blocks a search that reaches it with no typing or clicking on the site's own form. A search URL that carries the trip, opened without that input, lands on a human check most of the time, while the homepage itself loads. On any aa.com task, enter a trip through the site's form and never put it in a URL. This file has no check-in job.

## American Airlines flight search

### When to use

A read-only check of American's cash fares runs without this section: read American's rows with the `site-google-flights` skill. Dispatch this section only when the user asks for aa.com itself or for a fare column Google Flights does not show. The parent needs origin and destination IATA codes, dates, the adult and child counts, and the count of children under 2 with their own seat. The user gets each outbound flight's times, duration, stops, flight numbers, and the price in each fare column. Awards have their own section below.

### Fastest path

Results load on a session-bound `/booking/choose-flights/1`. The homepage form's advanced search link opens a fuller form on `/booking/search/find-flights`.

aa.com cannot add lap infants before booking, so they are not part of the search.

### Dispatch snippet

```
Read aa.com's cash fares for <ORIGIN> to <DEST>, <One way|Round trip>, departing <YYYY-MM-DD>, returning <YYYY-MM-DD or none>, for <ADULTS> adults, <CHILDREN> children, and <INFANTS IN SEAT> infants with a seat.
aa.com's bot check blocks a search that reaches it with no typing or clicking on its own form, so do not put the trip in a URL. Open https://www.aa.com/homePage.do, let the form finish loading, enter the trip through its controls, and press Search once. Dismiss a Privacy and cookies popup if it shows. Its advanced search link opens a fuller form. Name in your report anything the form would not take.
When flight rows with prices show, read each outbound row: depart and arrive times (+1 = next day), duration, stops with connecting airports, flight numbers, and the price in every fare column, named as the page header names them. A sold-out or missing cell is not available.
If the page says no flights match, report an empty result. If the grid stays empty, report empty_grid with the URL and stop.
Return a table sorted by price, the page URL, and one screenshot path. Read only: never click a fare or Continue.
If you see Access Denied, Challenge Validation, a captcha, sign-in or password, 2FA, or payment wall, stop and report the URL.
Site guide ground rules. If a page asks you to sign in, enter a 2FA code, solve a captcha, or pay, stop there and report its URL and what it asks for: the agent that sent you handles those with the user. Report as soon as a stop rule is met, one line per item, only the fields asked for, no page dumps.
```

### Read the result

On the domestic routes checked, the columns were Main, Main Extra, and Premium; other routes may show other columns, so take the names from the header. Each cell reads "One way from $X", the cheapest fare in that family. A "more fare options" expander lists the fares inside it, which this search does not open. Prices are per traveler unless the page says total. Round trip pages show outbound rows first; return rows render only after an outbound is picked, which this search must not do.

### When blocked

- Tells are an "Access Denied" page with a Reference number, or a "Challenge Validation" page asking "Please confirm you're a human".
- After a block or `empty_grid`, do not dispatch again. Read American's rows with the `site-google-flights` skill.

## American Airlines award search

### When to use

The user wants AAdvantage award pricing (miles plus taxes and fees) for a route and date. Google Flights shows cash fares only. Award prices may sit behind an AAdvantage sign-in. This section stops at that wall and reports; do not read award prices off the cash results.

### Fastest path

When the subagent reports `award_signin_required`, the parent decides: a sign-in on the cloud computer by the `sign-in` skill's order (FillVaultLogin, the Secure Form, then Take over) and the same snippet again, or cash fares from Google Flights with a note that award pricing needs the user's sign-in. AAdvantage credentials never go in the Task text.

### Dispatch snippet

```
Read aa.com's award prices in miles for <ORIGIN> to <DEST>, <One way|Round trip>, departing <YYYY-MM-DD>, returning <YYYY-MM-DD or none>, for <ADULTS> adults, <CHILDREN> children, and <INFANTS IN SEAT> infants with a seat.
aa.com's bot check blocks a search that reaches it with no typing or clicking on its own form, so do not put the trip in a URL. Open https://www.aa.com/homePage.do, let the form finish loading, choose its miles option, enter the trip through its controls, and press Search once. Dismiss a Privacy and cookies popup if it shows. Its advanced search link opens a fuller form. Name in your report anything the form would not take.
If an AAdvantage sign-in blocks the page, stop and report award_signin_required with the URL. Do not type a username or password.
When flight rows with miles show, read each outbound row: depart and arrive times (+1 = next day), duration, stops, flight numbers, cabin, miles, and the cash taxes and fees.
If the page says no award seats are available, report award_no_results; if nothing renders, report award_results_unreadable with the URL.
Return a table sorted by miles, the results URL, and one screenshot path. Read only: never click a fare or Continue.
If you see Access Denied, Challenge Validation, a captcha, password, 2FA, or payment wall, stop and report the URL.
Site guide ground rules. If a page asks you to sign in, enter a 2FA code, solve a captcha, or pay, stop there and report its URL and what it asks for: the agent that sent you handles those with the user. Report as soon as a stop rule is met, one line per item, only the fields asked for, no page dumps.
```

### Read the result

Report miles and cash taxes and fees side by side per cabin, with flight numbers and stops read as in the cash section. If the page rendered only after sign-in, say the prices are for that account.

### When blocked

- `award_signin_required` is a normal outcome for a logged-out cloud computer.
- After a stop code or a block, do not dispatch again; the search runs again only after a signed-in hand-off.
- Same Akamai tells as the cash section.

## American Airlines booking a picked flight

### When to use

The user picked an American Airlines flight, from Google Flights or the search section, and none of your tools books it in chat. The parent needs the flight numbers and departure time of each leg, the dates, the fare column, and the adult, child, and seated-infant counts. aa.com adds lap infants only after booking, so tell the user up front to add them from the trip's Manage reservation page ("Add infant in lap"), or at the airport on some itineraries. Fill `<CHECKOUT LINK>` with a link to these flights that the user sent only when its host is aa.com or a subdomain of it; otherwise leave the slot as is. Fill `<EXTRAS>` as the `flight-booking` skill's extras step says. The subagent selects those fares and stops at the first page that asks for travelers, a sign-in, or payment. The parent fills that page as the `flight-booking` skill says and resumes the same subagent.

Fill `<GOOGLE FLIGHTS LINK>` with the Google Flights link for these flights from a read of Google Flights when you have one and it is on `www.google.com/travel`; otherwise leave the slot as is, and the subagent skips that way in. Do not build a link for this dispatch.

aa.com shows only the cheapest fare in each column, so the subagent selects that fare and reports its name. Name that fare to the user before the payment SendToUser (type widget) question.

### Fastest path

The subagent clicks Google Flights' Book with American handoff itself, from `<GOOGLE FLIGHTS LINK>`, only when the checkout link is missing or fails, and searches aa.com's own form last.

### Dispatch snippet

```
Goal: on aa.com, reach the first page that asks for traveler details, a sign-in, or payment, with flights <AA flight numbers>, <ORIGIN> to <DEST> on <YYYY-MM-DD> at <HH:MM> (return <RETURN YYYY-MM-DD HH:MM>), selected in the <fare column> fare for <ADULTS> adults, <CHILDREN> children, and <INFANTS IN SEAT> infants with a seat.
aa.com's bot check blocks a search that reaches it with no typing or clicking on its own form, so apart from the link in 1, do not open an aa.com URL that carries the trip. Ways in, in order; take the next when one does not put you on aa.com with these flights:
1. <CHECKOUT LINK>, if it is an aa.com link. If it opens neither these flights nor an aa.com search page, also report checkout_link_failed with its URL.
2. <GOOGLE FLIGHTS LINK>, if it is a www.google.com/travel link: select these flights, follow Book with American, and wait for the aa.com page it opens.
3. The search form on https://www.aa.com/homePage.do, entered through its controls, then the <fare column> cell for these flights (the cheapest fare if options open; report its name).
On any way in, dismiss a Privacy and cookies popup.
If a flight or its fare is missing or sold out, report fare_not_available with the URL and stop.
Extras, before or after the traveler page: add exactly <EXTRAS> and decline every other offer, upgrade, and insurance. If one won't add, report extra_unavailable with the page's reason and continue.
Stop at the first page that asks for traveler details, a sign-in, or payment. Report its URL, the way in you used, the fields it shows, the flights and fares selected, each extra's price, and the total shown, with one screenshot path.
If the total isn't for <ADULTS + CHILDREN + INFANTS IN SEAT> seated travelers or a flight differs from the ones above, report the difference and stop. Access Denied, Challenge Validation, a captcha, password, or 2FA prompt on any way in: stop and report the URL.
Site guide ground rules. If a page asks you to sign in, enter a 2FA code, solve a captcha, or pay, stop there and report its URL and what it asks for: the agent that sent you handles those with the user. Report as soon as a stop rule is met, one line per item, only the fields asked for, no page dumps.
```

### When blocked

- Same Akamai tells as the search section.
- If the passenger page rejects a child's date of birth for the child type, report it to the user rather than guessing another type.
- After a block, a site error, a stop code, or the user skipping a help request, do not dispatch again. Send the user the link the `flight-booking` skill's stopped-booking step names.

## Working with the subagent

Recipe steps name actions, not tools. A page script, a scroll, or a fill lands on whichever browser tools the subagent holds, and the ground rules of a snippet with a page script say how to run it. A subagent without a page-script tool reads what the snapshot or a shell fetch shows and names that read in its report.

A bot wall on this site is rarer when the user's Mac route is on, since the browser then goes out through their own connection; the terminal never does. If a wall stops the work and the Mac route is off, say once that switching on "Browsing through this Mac" on Atlas's Connectors page on their Mac can help.

Fill in every URL you know before you dispatch. A dispatch that changes something on the site (a cart, a booking, a form) never goes out without its URL. A read-only lookup may start from a name and a place when its section allows it. When the Fastest path is a shell call, run it with a short timeout and never queue a second lookup behind it. A failed call follows the section's own rule for that response (a single retry, a fresh key, or stop and report); when the section has no rule for it, or the call hangs, dispatch the subagent at once. When the section says the call is unreliable from the cloud computer, dispatch in the same round and stop the subagent with `StopSubagent` if the call returns first. A change to a job in flight goes to the same subagent, with `MessageSubagent` while it runs and `Task` with `resume` after it reports. A fresh dispatch spends rounds finding a tab and re-reading the page before it does anything.
