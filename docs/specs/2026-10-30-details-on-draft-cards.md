# 15: Grok Bot's details on draft cards

**What to build:** Draft cards show their fields editable without pressing Edit, the rate-limit line while sending ("Gmail is rate limiting, retrying in N s" / "still rate limiting, nothing was sent"), "Changed in this revision" highlighting after a redraft, Allow recipient as a visible key, and the user's day around the meeting on an invite.

**Blocked by:** 04

**Status:** done

- [x] Allow recipient as a visible key ("Always allow these recipients", the draft menu's Add rule as a key of its own)
- [x] Fields editable without Edit: a click on a waiting card's words opens its editor there, the field clicked focused; the card's other keys (Save to Drafts, Not now, Change it) stay until then
- [x] The rate-limit line: while a send waits out a 429 ("Gmail is rate limiting, retrying in N s"), and "… is still rate limiting, so nothing was sent. Try again in a few minutes." once Atlas stops waiting
- [x] "Changed in this revision" highlighting: after a change in words, or Atlas's newer draft in place of one still waiting, the card names the fields it changed and marks them
- [x] The user's day on an invite: the day's other meetings, read when the card is made, with the meeting in its place; gone once an edit moves it to another day
