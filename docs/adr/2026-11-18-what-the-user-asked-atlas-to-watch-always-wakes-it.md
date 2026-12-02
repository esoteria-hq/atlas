# What the user asked Atlas to watch always wakes it

Status: accepted (2026-11-18). Amends
[Jev decides which ambient app changes wake Atlas](2026-11-01-jev-decides-which-ambient-events-wake-atlas.md)
and
[Automated mail wakes Atlas only when the user asked it to watch that thing](2026-11-11-automated-mail-wakes-atlas-only-when-asked.md).

## Context

The user asks in chat: "keep an eye on PR #512, tell me when its CI fails, close it out when it
merges." Atlas saves that watch as an Open item (`api/one_watch.py`), and news about it reaches
Atlas through the Decision model (Jev) like any other app change. Jev's stop questions can drop
it. A passed check on that PR scored "nothing to act on" 0.82 live
(run `2026-11-11-09-16-14-28394`), and the 11-11 ADR made it stay asleep on purpose: "asked to
watch" lifts only the `automated` stop. So a filter model, not Atlas, decided that the user would
not want to hear it, and Atlas never saw the news about the thing it was asked to follow.

Grok Bot keeps no filter between a watch and its run. A watch the user asks for is a routine with
an exact listener (a GitHub listener scoped to one PR, an email listener on an inbox,
`~/code/atlas-studies/grokbot/ROUTINES.md:123-127`), preferred over polling and deleted on merge
or close (`ROUTINES.md:97-99`). The event wakes the run directly, and the run decides "who is
worth telling", following the run note "stay quiet unless there's something worth telling you"
(`~/code/atlas-studies/grokbot/PROACTIVITY.md:158`). Atlas already lets a routine's own events
skip Jev; an Open item the user asked for had no such path.

## Decision

News about an Open item the user asked Atlas to watch, while Atlas still tracks it, always wakes
Atlas. The Wake-up decides what, if anything, to tell the user; its instructions already say a
routine report on a watched thing (a check passed) brings no card unless the user asked to hear
it. An item counts when it is open, its monitoring is neither paused nor stopped, and work the
user asked for (their chat, a routine they accepted, a check finishing their task) made it or
wrote onto it, not only Atlas's own (a Wake-up, a Round). Writing onto it counts because a chat
asked to watch what an item Atlas opened already cites writes onto that item instead of a new
one: live on 2026-11-18 (runs `2026-11-18-15-12-45-2138` and `2026-11-18-15-13-10-2410`), a
Wake-up opened the PR #512 item and the Dana item before the user asked on Home, and both items
kept the Wake-up as their origin. One test in code says so (`ambient_decision.watched`), and both
rules use it. Neither rule applies to the user's own message on a watched thread: that is the
user acting, not news coming to them, so the Decision model still judges it, and "the user already
handled it" can leave it asleep.

1. **Exact.** Before Jev is asked, if any open item that cites the change's own source exactly
   (the match the Wake-up uses to give its card an item, `open_items.all_citing_change`) is
   watched, the change wakes Atlas with no call. Any, not only the oldest: live on 2026-11-18
   (run `2026-11-18-15-34-00-30702`) an item Atlas opened on Dana's order form cited the PR's
   thread too, and the merge's mail went to Jev. The kept decision names the item and the model
   "watched item", with no scores. A failed call keeps no scores too, but its model is empty.
2. **Matched.** After Jev answers, if its `which_item` is a watched item, the change wakes Atlas
   whatever the stop questions say. Its scores are kept as before.

Everything else is unchanged. Code still stops Atlas's own sends, duplicates, switched-off apps,
spam and Promotions before Jev. A routine's events still skip it. An item Atlas opened itself,
and an item whose tracking the user paused or stopped, keep Jev's verdict, stops included. No
table or column is added.

## Consequences

- More Wake-ups for watched items: every passed check, every comment, every push on a watched PR.
  Each is a full run that often ends quiet with no card. That costs model calls, which is the
  trade Grok Bot makes too.
- A wrong match by Jev to a watched item now wakes Atlas where a stop would have held it. The
  Wake-up reads the item and the change and can still end quiet.
- The Wake-up hears the cited item as Jev's guess (`events._item_hint`), since the kept decision
  names it. Its card belongs to that item either way.
  With it, the Wake-up hears the user's own words of the item and that a card tells them only
  what those words ask to hear: live, told only the item's id, it showed "CI is green now" to a
  user who asked to hear when CI fails in 2 runs of 6 (ESO-285, 2026-11-25).
- A round starts no second Wake-up beside one on that item while it is unfinished, as for any
  change whose kept decision names an item (`round_wake_ups.work_on`).

## Considered options

- **Jev decides fully (before this).** One filter for every change. It dropped news the user
  asked for, and its stops can't know what the user wants to hear about their own watch.
- **Code-only matching on subjects.** Wake Atlas when a change's words name the item. CI mail
  from GitHub sits on a thread of its own per run and names the PR by its title, not its number,
  so a subject match misses it; Jev's `which_item` reads the words and catches it. The exact rule
  covers the sources an item already cites, and the matched rule covers the rest.
