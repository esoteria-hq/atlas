# Rounds and Open items' checks

Rounds: each slot's round over the apps that tell Atlas of no change, and the upkeep the tick does before it; how an Open item's check is scheduled, and the source identities a private outcome check keeps. Moved from `atlas/api/AGENTS.md`.

Automatic scheduling reserves open_item:<id> subjects for document-owned checks and refuses a
second routine, directing Atlas to revise the entry instead. Other goal subjects retain ordinary
scoped scheduling. User chat/Compose maintains the same document; immediate replies stay on their
surface and later blockers use the check's card.

Private outcome checks retain current exact source identities at admission and dispatch so
Atlas can retrieve permitted source context before reading the outcome document. These identities
grant no authority. Their inherited tools add only safe card communication (`PublishResultCard`)
when originating in chat/Compose. Obsolete or revoked source investigations stop without marking
the unfinished goal as explicitly cancelled by the user.

Rounds (`api/rounds.py`, `.scratch/proactive-rounds/spec.md`): with `create_app(own_work={"rounds"})`
(the production CLI; tests opt in) a step of each pass starts a round each slot of the user's
day (`proactivity.rounds`: every 60 minutes from 8 to 20 by default) on the user's saved time zone;
before one is saved (a new profile whose desktop hasn't said it yet) no slot is taken or skipped,
since any other clock's day falls at the wrong hours of the user's. A slot's occurrence is its moment (`round:<UTC ISO>`, in
`rounds`), so a slot runs once even across a time-zone change; only the current slot runs after
downtime; no round starts while a round, or a Subagent of one, is ready, running or waiting on
something that ends by itself (a command, a busy provider, a place in the queue, a retry;
`rounds.at_work`, found through `rounds_by_task`), or while `proactivity.enabled` is false, nor
while the queue is full. A round brings no card, so nothing would show a wait of its on the user (a
sign-in, its allowance, a Check-in): a round left so, or waiting only on Subagents left so, doesn't
hold the next round back, and stays as it is. The day's first round
waits until that day's morning brief was delivered or ended without one (stuck, refused or
failed), and no longer than its window (`MORNING_WINDOW` after its time), whatever the brief's
state; with the morning brief off, or no time zone saved, it runs at the
day's start. The round is admitted like a Wake-up (`Agent.admit`, trigger `round`, toolset `round`,
no Atlas card) with Atlas's own first message (`proactive/round_messages.py`): when the last round
ran and its note, the day's morning brief for its first round, every connection with its
connection_id and a line per product (those that tell Atlas of changes, else the app as a whole;
the Mac's apps, `device:<id>`, only for a Device on the line now) saying when it was last looked
at (`store/last_looked.py`: a round that named it in its `WriteRoundNote` apps, at that round's start,
or a Wake-up's fresh read of it, `event_messages.add_fresh_read` via
`capabilities.read_product`), every open Open item with its live cards (past a 40,000-character
budget it says how many are left and the offset to page them with `UpdateOpenItems`), Atlas's work in
progress with the item each belongs to, and what other work did since the last round
(`proactive/round_other_work.py`, from `store/other_work.py`; the last three days for the first round
ever): the Wake-ups rounds started, each with its item, the round's reason, when and how
it ended (`store/round_wake_ups.py`), then the other Wake-ups and Open item checks with each one's
result and item, both those that started since and those started earlier whose task ended or
changed since (its `updated_at`), so one still at work at a round is told again when it ends, the
Open item changes since with the evidence and the work that made them, and Atlas's cards shown,
set aside, dismissed or withdrawn in the last three days, and, in the day's last round, that it
closes the day. Each of those parts is newest first
within 10,000 characters and says how many older ones it left out. The round records the
(connection_id, product) pairs its message listed (`rounds.apps_json`), the only ones its note
may name. A round's sessions have source `round`; What Atlas did counts its work as Atlas's own
(`trail.atlas_tasks`). An Open item the round finds needing work now gets a Wake-up the round
starts (`StartWakeUp`, `round_wake_ups.start`), never its check set to now
(`docs/adr/2026-11-05-the-round-starts-wake-ups.md`).

An Open item's Next check needs no round: each pass starts a Wake-up for every item whose Next
check has come, a few at a time (`proactive.next_check_wakes`,
`docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md`), or, for an item one of the user's
chats opened, a Comeback in that chat once it is quiet
(`docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md`). Once a slot's round is done, the tick
(`rounds.Rounds`, one for the upkeep loop) remembers that slot and its later passes read only the
clock and config.yaml. The day's last slot's round is told it closes the day: every item that still
needs watching should leave with a future check. `proactivity.end_of_day_hour` is accepted and
ignored. Once a round's task has ended, a pass step of its own (`day_starters.RoundEnds`, own work
`day_starters`) prepares the day's starters again (`docs/guides/api/briefs.md`); the round's run
and prompt know nothing of it.

## Listing Open items

`open_item.list {area?, offset, limit}` (`api/open_item_list.py`, `store.open_item_list`) is what
Operations' `Open` draws: each open item's heading, whose move it is, when it was opened
(`since`), its deadline, its next check, its people, the work area of the task that started it
and the chat that task is for (a Subagent's item is its root task's chat's). The user's moves come
first, then the nearest deadline, then the oldest; with an area, only that area's; at most 50 a
page, with `total` and `next_offset`. It changes nothing, and nothing else of an item (its notes,
sources, Next check's reason, history) leaves the engine: the items stay Atlas's private record,
read one at a time by the model (`docs/adr/2026-11-11-open-items-are-records-read-one-at-a-time.md`).
