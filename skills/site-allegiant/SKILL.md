---
name: site-allegiant
description: "Allegiant site guide: fares, or booking a picked flight."
---

# Site guide: Allegiant

Read this before you dispatch a computerUse subagent to this site. Follow the Fastest path, fill in every URL you know, then paste the Dispatch snippet into the Task text as written. The subagent does not read skills, so every rule it needs is in the snippet, including the ground rules at its end. Secrets never go in the Task text. They come through `RequestUserForm`.

Jobs in this file: Allegiant flight search; Allegiant booking a picked flight.

## Allegiant flight search

### When to use

The user wants Allegiant's fares and schedules for a route and date. Allegiant does not sell through Google Flights, so allegiantair.com is the only source. The parent needs origin and destination IATA codes, dates, and the count of adults, children, and lap infants.

### Fastest path

Open the home page, wait out the Cloudflare check without touching the page, and search with the site's form.

### Dispatch snippet

```
Open https://www.allegiantair.com/
Allegiant shows a Cloudflare check that clears by itself in about 10 s when the page is left alone; a reload or a click restarts it. Wait for the search form to appear, up to 30 s. If the check asks for input or is still there, report blocked with the URL and stop.
Search <ORIGIN> to <DEST> on <dates> for <ADULTS> adults, <CHILDREN> children, and <LAP INFANTS> lap infants with the site's own form.
For each outbound flight read its depart and arrive times, flight number, and the price shown. If the page says no flights match, report an empty result.
Return a table sorted by price plus the page URL and one screenshot path. Read only. Never click a price or Continue.
If you see Access Denied, a sign-in, or a payment page, stop and report the URL.
Site guide ground rules. If a page asks you to sign in, enter a 2FA code, solve a captcha, or pay, stop there and report its URL and what it asks for: the agent that sent you handles those with the user. Report as soon as a stop rule is met, one line per item, only the fields asked for, no page dumps.
```

### When blocked

- After a block, do not dispatch again. Tell the user Allegiant's fares could not be read and send them the home page link.

## Allegiant booking a picked flight

### When to use

The user picked an Allegiant flight, from Google Flights or the search section, and none of your tools books it in chat. The parent needs the flight numbers and departure time of each leg, the dates, the origin and destination airport codes, the fare the user chose, and the count of adults, children, and lap infants. The subagent sets each traveler count in the search form. The snippet never opens a link to these flights that the user sent: the booking starts from the site's own search. Fill `<EXTRAS>` as the `flight-booking` skill's extras step says. The subagent selects those fares and stops at the first page that asks for travelers, a sign-in, or payment. The parent fills that page as the `flight-booking` skill says and resumes the same subagent.

The final purchase click can load without end; it is the same check the search page runs. Have the subagent that clicks it wait up to 30 s without clicking again or reloading and, if no confirmation shows, report the purchase as unconfirmed and stop.

### Fastest path

Open the home page, wait out the Cloudflare check, and search with the site's form.

### Dispatch snippet

```
Open https://www.allegiantair.com/
Allegiant shows a Cloudflare check that clears by itself in about 10 s when the page is left alone; a reload or a click restarts it. Wait for the search form to appear, up to 30 s. If the check asks for input or is still there, report blocked with the URL and stop.
Search <ORIGIN> to <DEST> on <dates> for <ADULTS> adults, <CHILDREN> children, and <LAP INFANTS> lap infants with the site's own form. Select flight <flight numbers> leaving at <HH:MM>; for a round trip, select the return flight the same way. If a flight is missing or sold out, report flight_not_found with the URL and stop.
Pick the fare that matches <fare>'s inclusions. If none does, report the fare names and prices shown and stop.
Extras, before or after the traveler page: add exactly <EXTRAS> and decline every other offer, upgrade, and insurance. If one won't add, report extra_unavailable with the page's reason and continue.
Stop at the first page that asks for traveler details, a sign-in, or payment. Report its URL, the fields it shows, the flights and fares selected, each extra's price, and the total shown, with one screenshot path.
If the total isn't for <ADULTS + CHILDREN> seated travelers or a flight differs from the ones above, report the difference and stop. If you see Access Denied or a check that asks for input, stop and report the URL.
Site guide ground rules. If a page asks you to sign in, enter a 2FA code, solve a captcha, or pay, stop there and report its URL and what it asks for: the agent that sent you handles those with the user. Report as soon as a stop rule is met, one line per item, only the fields asked for, no page dumps.
```

### When blocked

- Tells. A Cloudflare check that asks for input or is still there after 30 s, or Access Denied.
- After a block, a site error, a stop code, or the user skipping a help request, do not dispatch again. Send the user the link the `flight-booking` skill's stopped-booking step names.
- If the page asks for a password, 2FA code, captcha, or payment, stop. Do not solve or bypass. Report which wall appeared and the URL it was on.

## Working with the subagent

Recipe steps name actions, not tools. A page script, a scroll, or a fill lands on whichever browser tools the subagent holds, and the ground rules of a snippet with a page script say how to run it. A subagent without a page-script tool reads what the snapshot or a shell fetch shows and names that read in its report.

A bot wall on this site is rarer when the user's Mac route is on, since the browser then goes out through their own connection; the terminal never does. If a wall stops the work and the Mac route is off, say once that switching on "Browsing through this Mac" on Atlas's Connectors page on their Mac can help.

Fill in every URL you know before you dispatch. A dispatch that changes something on the site (a cart, a booking, a form) never goes out without its URL. A read-only lookup may start from a name and a place when its section allows it. When the Fastest path is a shell call, run it with a short timeout and never queue a second lookup behind it. A failed call follows the section's own rule for that response (a single retry, a fresh key, or stop and report); when the section has no rule for it, or the call hangs, dispatch the subagent at once. When the section says the call is unreliable from the cloud computer, dispatch in the same round and stop the subagent with `StopSubagent` if the call returns first. A change to a job in flight goes to the same subagent, with `MessageSubagent` while it runs and `Task` with `resume` after it reports. A fresh dispatch spends rounds finding a tab and re-reading the page before it does anything.
