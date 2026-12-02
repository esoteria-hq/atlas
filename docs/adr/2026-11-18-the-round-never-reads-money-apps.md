# The Round never reads money apps

Status: accepted (2026-11-18). Amends
[The round starts Wake-ups](2026-11-05-the-round-starts-wake-ups.md) and
[Atlas does rounds, not routines](2026-10-19-atlas-does-rounds-not-routines.md).

## Context

The hourly Round goes over every connected app that can't tell Atlas of its changes. Before this
change, the user's money apps were among them. A Brex connection, like Stripe, Ramp, QuickBooks
or Mercury, showed in the Round's first message as `Brex: never looked at`
(`atlas/proactive/round_messages.py:120-125`, which kept every connection whose provider wasn't in
`TELLS_OF_CHANGES`). The Round's tools included `ListFinanceActions` and `RunFinanceRead`
(`atlas/tools/toolsets.py:215-216` in the proactive set, which `wake_up` and then `round` copy at
`toolsets.py:567-588`). Its Subagents got them from the child toolset
(`atlas/tools/subagent_types.py:334` and `:352`). `RunFinanceRead` checked only that the app was
switched on and connected (`atlas/tools/finance.py`, `connected`). A money app alone also counted
as something to go over (`round_messages.has_anything`), so a user with only Stripe connected got
an hourly model call. The new tests confirmed each of these on `main`. A Round's Subagent read
Brex, and a Brex-only profile ran a Round.

Row 42 of the engine's remaining work (V34, Finance's Now) proposed a `finance_picture` that the
Round would refresh every hour, and asked whether the Round may read money apps with no task
asking. Vivek answered no on 2026-11-18 (ESO-220), and asked for it to work as Grok Bot's does.

Grok Bot's proactive check doesn't read money apps. The researcher it may start "reads Gmail,
Calendar, Outlook, Slack, Teams, Drive, Docs, Sheets, Notion, Linear and GitHub (plus the
existing read-only tools)" (`~/code/atlas-studies/grokbot/updates-2026-11-16/initiative/research/README.md:11-12`),
a list with no money app in it. A routine the check makes "must fire on an event (…), never on a
schedule, since a schedule only repeats the wake you are already on" (same file, lines 294-296).
So a regular read on a schedule is a routine the user sets up, and a watch is answered from
events.

## Decision

No work of the Round's reaches the user's money apps, to read, change or buy. A money app is any
finance provider (`config.FINANCE_SWITCHES`: Stripe, Link, Ramp, Brex, QuickBooks, Xero, Zoho Books,
Mercury, Expensify, Navan, and any added later), through its tools or `OpenUrl` on its site in
the cloud computer's browser (`app_sites.APP_SITES`, which names a site for every one of them).
The Round's work is:

- work with the Round's trigger (`round`), its Subagents' at any depth included. The hourly
  tidy-up, the settle and the one-time items cleanup run with that trigger too, so they are
  covered the same way;
- work one of those started that the user hasn't made theirs: a Wake-up the Round or the tidy-up
  started for an Open item, unless the item is the user's; a Next check's Wake-up on an item such
  work first wrote; the run of a routine such work set up; work carrying on the card of any of
  these (`item_cards.join`); and the research on what such a card is worth (`api.financial`, the
  financial toolset has `RunFinanceRead`).

Whether work is the Round's is stored on the work, not worked out when a call is made
(`store/round_started.py`). The work that started it doesn't last: the Round's session goes 30
days after it ends (`finished_work`, which takes `rounds.task_id` and the observations naming
it), and Round and Next-check observations go after 90 days (`observations.forget_context`). The
second version of this change followed those links back at each call, and a Round 40 days old
let its item's checks read Brex again once `finished_work_expiry.expire` had run. So the fact is
kept as each piece of work is admitted and carried forward from the work that started it:

- a root task takes it as it is admitted (`round_started.admitted`, in `events.enqueue`,
  `scheduler._record_run` and `item_cards.join`; `round_started.research_admitted`, which
  `financial._evaluate` hands the work behind the card it researches) into `tasks.round_work`;
  Subagents read their root's;
- an Open item takes it from its first writer (`next_check_authority.keep`) into
  `open_items.round_work`. Later writers don't change it, so a Round that re-sets the check of an
  item the user's chat opened doesn't make its checks the Round's, and forty days of a Round
  item's checks setting the next stay the Round's;
- a routine takes it from the work that set it up (`routine_automation`) into
  `routines.round_work`.

The user makes such work theirs, and money reads go through, when they:

- answer it or write into it (an answer, a correction, a Continue, a Hand back: any of their own
  directions, `task_directions.add_authority`). The task is theirs, and so is the Open item its
  card belongs to (`open_items.taken_by_the_user`), so the item's later checks read too;
- press Try again, Resume or Bring back on an item's check (`next_checks.run_now`, `resume`): the
  item is theirs;
- press Try again on a stuck card of such work (`task_methods._try_again`): the work and its item
  are theirs, as their answer makes them;
- opened the item in their own work (its first writer was theirs, `check_origin`
  `task_continuation`): a Wake-up the Round starts on it reads, as its Comeback does;
- save any edit of a routine Atlas set up, a rename too, on Routines or by asking in chat
  (`round_started.routine_adopted`). That clears the routine's fact and nothing else: it keeps
  its origin, the task it continues, its Open item and Auto Review's view of it as Atlas's own;
- press Run now on it;
- decide a card it raised: the call carrying out the card runs.

Atlas's own work outside the Round (a Wake-up an app's change woke, and that work's Next checks
and routines) and the user's own work (chat, Compose, a discussion of a card, a routine they
saved) reach money apps as before. A routine Atlas set up from an app's event counts as the user's
ask: it keeps reading money apps on its schedule. Vivek decided this on 2026-11-19. The event
answers why Atlas looks, so it isn't work nobody asked for, and only the Round's own hourly look
is fenced.

Code enforces it in three places:

- **What the Round goes over.** `capabilities.gone_over` leaves money apps out of the Round's list
  of apps and out of `has_anything`, so a money app alone gives the Round nothing to do.
- **What the Round is offered.** `toolsets.MONEY_TOOLS` (`ListFinanceActions`, `RunFinanceRead`,
  `ProposeFinanceChange`, `RequestCardPurchase`) are in `ROUND_NEVER_HAS`. A Round's Subagent
  finds its tools in the Round's catalog, so it has none either.
- **What any call may reach.** The action decision, the one place a call is refused, refuses it
  before it runs (`tools/unasked_money.py`, in `before_a_call.decide_call`), when the work's stored
  fact says it is the Round's (`round_started.by_the_round`): any tool that declares
  `Account("finance")`, whatever its handler does, and `OpenUrl` on a money app's site
  (`app_sites.app_of`). The model reads "Not run: work the hourly round started never reaches the
  user's money apps. Atlas reaches them when the user asks, or in a routine the user set up.
  Nothing was read, changed or bought." (`unasked_money.REFUSED`).

A money app's source health says so: "This app doesn't tell Atlas of changes, and Atlas never
reads it on its rounds. Atlas reads it when you ask, at the time a routine you set up says, or
while working on news from your other apps."

A money watch ("watch for any charge over $100") stays a standing check. A standing check also
wakes Atlas when an app's event names what it watches (the Decision model, `evals/noise/gate_cases.json`
`standing-check-names-it`: a Stripe payout email wakes Atlas for "Tell me whenever a Stripe
payout lands"), and that Wake-up is an app's change, so it may read the money app. The Round
answers the check from what it can read and never opens the money app for it. Only a regular look
inside a money app ("read Brex's spend every Friday") is a routine. The chat's standing checks
sentence says this (`prompt_sentences.STANDING_CHECKS`).

`tests/api/test_rounds_never_read_money_apps.py`, `tests/api/test_round_started_work_never_reads_money.py`,
`tests/api/test_round_work_outlives_its_round.py`, `tests/store/test_round_started.py`,
`tests/store/test_round_work_made_the_users.py` and `tests/tools/test_money_apps_in_round_work.py`
fail if a money app enters the Round's list, starts a Round on its own, is offered to the Round,
or answers a call from the Round, its Subagent, a Wake-up it started, a long run of its Next
checks (after the Round's own session has expired too), work carrying on its card (news an app's
change hands to it included), the research on what its card is worth or a routine it set up; or
if a Wake-up an app's change woke, a routine that Wake-up set up, the user's answer, their Try
again on a stuck card or on an item's check, their Resume or Bring back, work on an item their
chat opened, their edit of a Round routine, their Run now, a routine they saved, the research on
their own card or a card they decided loses its read; or if editing a Round routine changes its
origin, the task it continues, Auto Review's view of it or its stop when its item closes.

## Consequences

- **Finance's Now (row 42) reads the money apps when the user opens Finance or asks, not from the
  Round.** No `finance_picture` is refreshed hourly. A kept picture, if one is built, is written
  by the user's own read or by a routine they set up, and shows the time it was read.
- An Open item about money that an app's change raised keeps its money reads in that Wake-up and
  in its Next checks. If the Round finds it needs work now, the Wake-up the Round starts is
  refused the money app unless the user answers it, or has made the item theirs.
- A routine Atlas set up while working on an app's event (a Wake-up a new email woke, or that
  Wake-up's Next checks) reads money apps on its schedule, as a routine the user saved does. A
  money check that started from news keeps going without asking again; only the Round's own work
  is fenced.
- A routine the Round set up before this change and still due is refused its money reads from
  now on; the user can Run now, edit it, or set up their own. The migration that adds the stored
  fact (`202611181201_round_work_kept.sql`) marks what is still kept of earlier work as the engine
  would have marked it as the work was admitted, and `tests/store/test_round_work_kept.py`
  compares the two case by case. It marks the Round's runs, the Wake-ups they started on items
  not the user's then, and, down from those, the items each first wrote before the user directed
  it, those items' checks, the routines each set up before the user directed it, their scheduled
  runs and work carrying on their cards. The user's direction on work (any authority row but
  the one a routine's run begins with) leaves it unmarked and makes its card's item the user's.
  Try again, Resume, Bring back and a user's edit of a routine left no record before this
  change, so the migration can't see them. What was already gone stays unmarked.
- Not covered:
  - a custom MCP connector pointed at a money service is not a finance provider, so the Round may
    read it;
  - in the Round's browser, only `OpenUrl`'s address is checked. A `ClickElement` that lands on a
    money app's site, `ManageBrowserTabs` switching to a tab already on one, `GoBack` and
    `MoveInHistory` back onto one, and `ReadPageText` or `ReadPageElements` on a money app's page
    already in front aren't refused. The decision doesn't know the page in front: the last page
    Atlas keeps (`reviewed_calls.last_url`) comes only from calls Auto Review checks as they run,
    which leaves out reads, tab switches and history moves;
  - `RunMacCommand` and `Shell` reaching a money site.
- The "Watching …" line under Routines still names a money app as watched
  (`desktop/src/renderer/app/trail/Watching.tsx`, `watched`): the catalogue gives the desktop no
  way to tell a money app from another app that tells Atlas of no changes. Left for later.

## Considered options

- **The Round refreshes a kept finance picture every hour (row 42's proposal).** Rejected: an
  hourly read of the user's money that nobody asked for, which Grok Bot's check never does.
- **The Round reads a money app only for a standing check that names it**, as a routine naming
  Canva may reach it (`tools.app_connections.may_reach`). Not taken: the check is answered from
  news, as Grok Bot's routines fire on events.
- **A money watch becomes a routine on a schedule.** The first version of this change said so.
  Not kept: such a routine opens the money app on every run to look for news, the polling Grok
  Bot's check avoids, while a standing check already wakes Atlas on the app's own news.
- **Follow a Next check back to whoever last set it, with a limit on the walk.** The first version
  did. Not kept: each check that set the next added a step, so a Round item's follow-up got its
  money reads back once the walk ran past the limit, and a Round that re-set the check of the
  user's own item made its Comeback the Round's.
- **Follow the stored links back at each call, with no limit (the item's first writer, a
  Wake-up's starter, a routine's maker).** The second version did. Not kept: those links expire
  with the work they name (30 and 90 days), after which the Round's work read money again, and
  the walk missed work carrying on a card. Keeping the fact on the work costs three columns and a
  writer where work, items and routines are admitted, and holds for as long as the work does.
- **The refusal in the finance tools (`finance.connected`).** The first version did this. Not
  kept: a money tool added later that doesn't call `connected` would get through, and the action
  decision is where a call is refused (`atlas/tools/AGENTS.md`).
- **Take `UpdateRoutine` from the Round.** Not taken: the Round's prompt schedules later work
  with `UpdateRoutine` and a goal (`run_surface_text.ROUND_WORK`). The routine keeps that it is the
  Round's (`routines.round_work`), and each of its runs takes that as it is admitted.
- **Leave a Wake-up the Round starts its money reads.** Not taken: it is work nobody asked for,
  started on the Round's behalf, so it breaks the rule as the user meant it.
- **The user's edit makes a Round routine a routine they saved (origin `routine`).** The second
  version did. Not kept: any save, a rename too, changed far more than its money reads. Auto
  Review stopped treating its runs as Atlas's own (`Run.atlas_own`), the task it continued and
  its "set up from its round" context were dropped, and its Open item closing no longer stopped it
  (`open_item_routines.stop_for`); and it did so for every routine Atlas set up, not only the
  Round's. The edit now clears only the routine's stored fact.
