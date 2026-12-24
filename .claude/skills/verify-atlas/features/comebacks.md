# Comebacks

When the user leaves something unfinished in a chat (Atlas asked which hotel, and they went
quiet), the Open item that chat opened has a Next check. When it comes due and the chat is quiet,
Atlas takes a turn of its own in that same chat, a Comeback, instead of putting a card on Needs
you. It may say something (news, or one reminder), raise a card there, or say nothing. One that
speaks notifies once, `Atlas wrote`, and the notice opens the chat
(`docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md`).

## Sub-features

- `comeback-opens` a chat turn opens an Open item with a Next check and ends on a question; the item is the chat's.
- `comeback-speaks` the due check brings Atlas's message into the same chat: no user bubble, no new chat, nothing on Needs you or Home.
- `comeback-silent` a Comeback that says nothing leaves the chat as it was, before and after a reload, and notifies nothing.
- `comeback-private` words a Comeback ends on alone stay private.
- `comeback-later-check` a Comeback that sets a later Next check keeps it, and the next Comeback starts then; one that sets none leaves the item open with no Next check.
- `comeback-close` a Comeback that closes the item ends the Comebacks.
- `comeback-cards` a draft, an approval card or a question a Comeback raises shows in that chat, none on Needs you; deciding one carries on there.
- `comeback-remind-once` the first Comeback since the user wrote reminds; the next one, with nothing new, says nothing.
- `comeback-hold` the check waits while the chat's turn runs or waits on the user, and while proactivity is off; it starts once that ends.
- `comeback-fails` a failed Comeback sets the Next check 15 minutes on with no card; a second failure brings one stuck card with `Try again`, which brings a Comeback again.
- `comeback-stop` the user's Stop on a running Comeback stops it and stops following its item.
- `comeback-notice` a Comeback that spoke notifies once (`Atlas wrote: <its words>`), and the notice opens the chat; a second one notifies again.
- `comeback-first-writer` the first work to write an item decides: a chat's item a Wake-up later wrote still comes back to the chat; Atlas's item the user changed in a chat still gets a Wake-up.
- `comeback-not-followed` an item the user paused or stopped following brings nothing when due.
- `comeback-restart` a check due across an engine restart starts once; after an app restart each message shows once.
- `comeback-wake-up` an item Atlas opened itself, or one whose chat was deleted, still gets a Wake-up whose card waits on Needs you as `Atlas's check`.
- `comeback-own-check` a Next check a Comeback set while it still worked comes back once it ends, even when it came due meanwhile; a Comeback that set or cleared its Next check carries on after a busy model.
- `comeback-deleted-restart` a chat deleted while its Comeback works, the engine stopping before the deletion handed the check back: the next engine hands it back, and a Wake-up asks on Needs you.

## How to get to it (user POV)

- Note on routing (`atlas/store/comebacks.py`): direct chats (`chat_mode: "direct"`, started from Home or `Start a new chat`) and Atlas's own due items now route Comebacks to the Primary teammate's persistent chat (`Team` › `Atlas`, title `Atlas · Team · Atlas`, unread dot `aria-label="Atlas, unread"`, composer placeholder `Message Atlas…`) whenever `ensure_primary` has created the Primary teammate (which the desktop rail does on mount). Same-chat Comebacks occur in `chat_mode: "teammate"` sessions.
- The in-window toast `Atlas wrote: <words>` with its `Open` key (`button "Open: Atlas wrote: …"`)
  when the computer shows no notification (the Linux container never does).
- Needs you (rail `Needs you`), for stuck cards (and Wake-up cards only when no Primary teammate exists).

## Driving it with atlas-verify

Preconditions:

- `up --fixture productivity` and a clean `doctor` (in the Linux container,
  `infra/verify-linux/verify` in place of `$V`). Scripted: real engine and UI, no live-model
  judgment; label the evidence so. `fixture connect` first for the draft and approval cases (the
  fake Google and Linear accounts); every other case needs nothing connected.
- The scripted model ([comeback_scenario.py](../comeback_scenario.py)) answers by the words the
  user writes:
  - `Check back in <n> minutes` opens an Open item named by the words before it, its Next check
    `<n>` minutes on, and ends `I've narrowed it to two: the Harbour or the Alfama. Which should I
    go with?`. A second such message in the same chat opens a second item.
  - `When you come back, <what>`, in that message or any later one in the chat (the newest wins),
    picks what each Comeback does: `tell me the news` (speaks, `The Harbour dropped to €180 a
    night…`, and leaves no Next check), `clear the check and tell me the news` (first clears its
    Next check, `waiting for the hotels to write`, then speaks the same news on its second call),
    `tell me the news and check again in <m> minutes`,
    `check again in <m> minutes quietly`, `stay silent` (ends on nothing), `keep it to yourself`
    (ends on words alone), `close it`, `draft the email` (a draft to
    reservations@harbour-hotel.example), `comment on the issue` (a Linear comment held on an
    approval card), `ask me` (a line and a question widget), `take your time` (runs, held until
    `fixture release-busy`, then speaks), `take your time and check again in <m> minutes` (sets
    the Next check `<m>` minutes on, then runs held until `release-busy` and says `Looked at both
    rates again…`; the Comeback that check brings tells the news), `remind me once` (the default:
    speaks `Still holding both for you…` when its note says it wrote there on its own 0 times
    since the user wrote, else nothing).
  - `Take your time` holds the chat's turn running until `fixture release-busy`; `Ask me which
    one` makes it wait on a question widget; `Note the shortlist on the issue` raises an approval
    card in the chat; a message naming the Harbour or the Alfama gets `Noted. Nothing gets booked
    until you say go.`
  - Items by id (the id from `fixture comebacks`): `Update item <id>: <text>` rewrites its text,
    `Stop following item <id>` and `Pause item <id>` stop or pause following it, each the real
    UpdateOpenItems write from that chat. The app has no other way for an item with no card.
  - Titles: a message holding `hotel in Lisbon` is titled `Lisbon hotel`, `flight to Porto`
    `Porto flight`; anything else `Pilot outcome`, so use those two for the first two chats.
- Engine reads, one command each: `$V fixture comebacks` prints `chats` (how many chats the list
  shows), each open item (`next_check`, `due_in_seconds`, `origin`, and `goes`: `Comeback in chat
  <id>`, `Hold: its chat's turn … is running|waiting` or `Wake-up`), every `atlas.check` row (its
  task, `kind` `comeback` or `event`, `task_status` and `end`), every notice (`kind`, `heading`,
  `writes_first`, `delivered`) and every `Atlas's check` card. Save it with `> evidence/<name>.json`.
- `$V fixture comeback-due '{"item":"<id>"}'` sets that item's Next check a minute past (one with
  none too, as if a later check had been set); with no item, every chat item that has one. The
  next pass, within seconds, starts its work: wait 20 s, then read `fixture comebacks`.
  `$V fixture clock '{"minutes": <n>}'` moves the engine's clock instead, when time itself should
  pass; the lead is kept beside the profile (`home/verify-clock.json`), so the engine `restart
  engine` starts again keeps it. While a run works, move it in steps under a minute (`0.75`,
  `1.5`, …, a few seconds apart): a jump past its 60-second lease looks like a stalled engine.
- `$V fixture model-fails '{"status": 503, "words": "<words>"}'` makes the next model call whose
  input holds `<words>` answer busy once (503), as a busy model does; the run waits on it and
  carries on a few seconds later.
- `$V fixture hold-cleanup '{"task": "<id>"}'` makes the pretend cloud computer slow to remove that
  task, so a chat's deletion (`task_cleanup.forget_session`) waits there, after the task's Stop
  and `comebacks.leaving`, before it hands the check back; `fixture release-cleanup` lets it go.
  `$V restart engine` while it waits is an engine stopped mid-delete.
- `$V fixture proactivity '{"enabled": false}'` (and `true`) writes `proactivity: {enabled: …}`
  into `home/config.yaml`; `$V fixture writing-first '{"hours": {"start": "03:00", "end":
  "04:00"}, "zone": "UTC"}'` saves the user's hours and time zone (`{"hours": null}` for any hour);
  `$V fixture writing-first '{"notifications_a_day": 0}'` is the user's "stop pinging me" (`null`
  takes it back); each part not given is kept.
- `$V fixture wake-up-writes '{"item":"<id>"}'` makes the next Open item check's Wake-up write
  that item, then end quietly; `'{"text":"Globex owes the renewal answer"}'` makes it open a new
  item instead (Atlas's own, its Next check 30 minutes on). Trigger that Wake-up with
  `seed-overdue-items.py 1` (below). Prove who wrote what with `sqlite3 -readonly
  <profile>/atlas.db "select h.revision, t.trigger from open_item_history h left join tasks t on
  t.id=h.task_id where h.item_id='<id>' order by h.revision"` (`chat` or `event`).
- `$V restart engine` stops the engine and starts it again on the same port and profile (the app
  reconnects by itself); `$V restart app` does the same for the app, on a new DevTools port, its
  sign-in and window state kept. Run `doctor` after either.
- Where the user sees an item's Next check: Operations' `Still open` table
  (`desktop/src/renderer/app/work/board/OpenTable.tsx`, read from `open_item.list`) says when
  Atlas looks at each item again, and says nothing of it while following is paused or stopped. An
  item with a card shows Pause and Stop tracking only on that card. Check it against
  `fixture comebacks` (`next_check`) or the profile's `home/memories/OPEN_ITEMS.md` (`Next
  check:`).
- Another run may be up beside yours (a live-model verifier): `up` moves `.verify/latest` to the
  newest run, so pass `--run <your run id>` to every command once a second run exists.

Cases:

- **Opens** (`comeback-opens`). `$V click button "Start a new chat" --exact --in navigation:Atlas`, `$V
  fill textbox "Message Atlas" "Find me a hotel in Lisbon for 12-15 May. Check back in 30
  minutes. When you come back, tell me the news."`, `$V press Enter`, `$V see "Which should I go
  with?" --timeout 90000`. Screenshot. `fixture comebacks`: one item, `origin`
  `task_continuation`, `goes` `Comeback in chat <id>`, `due_in_seconds` about 1800, no rows.
- **Speaks** (`comeback-speaks`, `comeback-notice`). Go Home (`$V click button Home --exact --in
  navigation:Atlas`, so the window isn't on the chat, which settles its notice unshown), `fixture
  comeback-due '{"item":"<id>"}'`, then at once `$V see "Atlas wrote" --timeout 60000`, `$V
  screenshot comebacks/toast`, `$V snapshot comebacks/toast` (text `Atlas wrote: The Harbour
  dropped…` and its `Open` key) and `$V click button "Open: Atlas wrote"` before the toast fades:
  `$V title` reads `Lisbon hotel · Chats · Atlas` and the chat shows the message under the
  question, with no bubble of the user's for the wake. `fixture comebacks`: one row, `kind`
  `comeback`, `task_status` `completed`; one `message` notice, `writes_first` 1, `delivered` 1;
  `chats` unchanged; no check card. `rpc execution.list '{}'` reads `cards: []`, and Needs you
  reads `Nothing is stopping Atlas.` (screenshot). `rpc session.history
  '{"session_id":"<chat>"}'` lists the user's message and two of Atlas's.
- **Silent** (`comeback-silent`). A second chat: `Find me a flight to Porto on 12 May. Check back
  in 30 minutes. When you come back, stay silent.` Save `rpc session.history` before, make it due
  while the chat is on screen, save it after: the same messages; the screenshot after `$V reload`
  shows no new bubble; `fixture comebacks` has the row `done, nothing` and no new notice.
- **Later check, kept** (`comeback-later-check`). A chat ending `When you come back, tell me the
  news and check again in 45 minutes.`: after the Comeback the item's `next_check` is 45 minutes
  on, `check_reason` `to look at the rates again`; make it due again for a second message and a
  second `message` notice (E8). After `tell me the news` alone, `next_check` is null and the item
  still listed (open, waiting for news).
- **Next look moves in an open chat** (`comeback-later-check`). Keep the chat on screen
  throughout. `tell me the news and check again in 45 minutes`, made due: `Next look` under the
  news. Send `When you come back, check again in 60 minutes quietly.`, then 21 notes (`Note <n>:
  the Harbour has a rooftop pool, right?`, each waiting for its `Noted.`), so the news sits above
  the newest 20 turns, kept on screen. Move the clock a few minutes (`fixture clock`, steps under
  a minute) and make it due: `fixture comebacks` reads `done, nothing` and the new `next_check`,
  and the chat's `Next look` reads that time with no reopening (`snapshot`, `screenshot <step>
  toolbar "Message actions" --nth 2` scrolls to it). Before the fix it kept the old time while
  `session.history`'s older page said the new one. Driven 2026-11-26 in the Linux container,
  scripted: `2026-11-26-04-54-01-35` on main (5:57 kept, the engine at 6:03, then 6:08) and
  `2026-11-26-05-12-20-35` with the fix (5:57 to 6:20, then 6:24; a later Comeback that spoke
  took it, 6:12, off the kept one).
- **Next look once while a Comeback works** (`comeback-later-check`). In a chat whose
  Comeback spoke with a Next look, send `When you come back, take your time and check again in 20
  minutes.` and make it due: `fixture comebacks` reads the row `working` and the new
  `next_check`. Go Home and open the chat again: `snapshot` has one `Next look`, the new time,
  under the Comeback that spoke, and the one at work shows its divider with none. `fixture
  release-busy`: it says `Looked at both rates again…` and Next look moves under it. Before the
  fix both said the new time until the run ended. Driven 2026-11-26 in the Linux container,
  scripted, run `2026-11-26-05-27-12-35`: the engine's code before the fix (two, 5:49), then
  `restart engine` on the fix (one, 5:56).
- **Hold while busy** (`comeback-hold`). In a chat whose item has a Next check, send `Take your
  time comparing them.`, make the item due: `goes` reads `Hold: its chat's turn … is running`, and
  no new row appears over two passes (screenshot of the working orb). `fixture release-busy`: the
  reply `Compared them…` shows, and within a pass a new row runs the Comeback. The same with `Ask
  me which one to hold.` (`Hold: … is waiting` while the question waits; answer `Harbour`, then
  the Comeback starts).
- **Proactivity off** (`comeback-hold`). `fixture proactivity '{"enabled": false}'`, make an item
  due: no new row, `next_check` stays in the past. `fixture proactivity '{"enabled": true}'`:
  within a pass the row and the Comeback.
- **Remind once** (`comeback-remind-once`). A chat with no `When you come back` (the default):
  the first Comeback says `Still holding both for you…`; `fixture comeback-due` on the same item
  again (no new message from the user): the row reads `done, nothing`, no new notice.
- **Cards in the chat** (`comeback-cards`, after `fixture connect`). `draft the email`: the
  chat shows the email card (`Send`, `Save to Gmail Drafts` — `Save to Outlook Drafts` for
  Outlook, `Save to Drafts` fallback — and `Discard`) and `The email to the Harbour waits for your
  Send.`; `rpc execution.list` `cards: []`. `comment on the issue`: the approval card
  `Allow Atlas to comment on Pilot in Linear?` (`Deny`, `Allow`); after `Deny` the chat shows the
  denied line and `Okay, that's settled.`. `ask me`: `The Harbour dropped to €180 a night.` and
  the widget `Which hotel should I hold?`; pick `Harbour` and the chat reads `Holding that one for
  you; nothing is booked until you say go.`, the row `done, told: …`.
- **Private words, close** (`comeback-private`, `comeback-close`). `keep it to yourself`: the chat
  shows nothing new. `close it`: the item leaves `fixture comebacks`' items; no Comeback after.
- **Failure** (`comeback-fails`). In a chat with `tell me the news`: `fixture model-fails
  '{"status": 400, "words": "Nobody wrote. Open item"}'`, make it due: the row reads `failed: …`,
  `next_check` about 15 minutes on, `check_reason` `the last check failed; trying again`, no
  card, and the chat shows nothing new (D1; see Gotchas). Again (`model-fails`, `comeback-due`):
  Needs you shows `A check that keeps failing` with `Try again` (screenshot). `Try again`: within a
  pass a Comeback speaks in the chat and the card is gone.
- **Stop** (`comeback-stop`). A chat with `When you come back, take your time.`, made due: the
  chat shows its working orb and `button "Stop"`, the row `working: its run is going`. `Stop`:
  the row reads `dropped: stopped` and the item's `monitoring` `stopped` with no Next check.
  Run `fixture release-busy` afterwards so the held stream ends.
- **Atlas's own item** (`comeback-wake-up`). `ATLAS_HOME=<profile> uv run python
  .claude/skills/verify-atlas/seed-overdue-items.py 1` (in the container, `verify exec uv run
  python …`): its row's `kind` is `event`, and Needs you shows `Atlas's check` `Should Atlas
  follow this up now?`. A deleted chat: open a chat with `Check back in`, then delete it (`rpc
  session.delete '{"session_id":"<chat>"}'`, the rail's Delete calls the same) and make its item
  due: `goes` reads `Wake-up` and the same card lands on Needs you.
- **Opened in a page's ask box** (A7). `ATLAS_HOME=<profile> uv run python
  .claude/skills/verify-atlas/seed-documents.py`, `$V reload`, open Home's `Two renewals need you
  before noon`, `$V fill textbox "Ask about this brief" "Find me a hotel in Lisbon for 12-15 May.
  Check back in 30 minutes."`, `$V press Enter`, `see "Which should I go with?"`: `fixture
  comebacks` lists the item (its text the user's own words), `origin` `task_continuation`, `goes`
  `Wake-up`. Made due: a row of `kind` `event` waiting on `answer`, and Needs you shows `Atlas's
  check` `Should Atlas follow this up now?`; no chat is added.
- **Opened from a card's Ask Atlas** (A9, after `fixture connect`). `fixture cards`, then `fixture
  own-result` and `fixture settle` (without `cards` first the Wake-up has no scripted answer and
  fails). On Home open `Globex renewed for another year, new` and press `Ask Atlas`: it opens a new
  chat (`Ask Atlas about this`) with the card attached rather than an inline discussion box. `$V
  fill textbox "Message Atlas" "Find me a flight to Porto on 12 May. Check back in 30 minutes."`
  (placeholder `Ask Atlas about this…`), `$V press Enter`, `see "Which should I go with?"`: this
  creates a normal user chat (`source='chat'`) linked to the card (`executions.link_chat`), so the
  item's `origin` is `task_continuation` and `goes` reads `Comeback in chat <id>` (not `Wake-up`).
  Made due: a Comeback in that chat (`kind` `comeback`), with no `Atlas's check` card on Needs you.
- **Who wrote it first** (A11, A12). A12: a chat with `Check back in`, then `fixture
  wake-up-writes '{"item":"<chat item>"}'` and `seed-overdue-items.py 1`; the history shows a
  `chat` revision then an `event` one, `origin` stays `task_continuation`, and the item made due
  comes back to the chat. A11: `fixture wake-up-writes '{"text":"Globex owes the renewal
  answer"}'` and `seed-overdue-items.py 1`; the new item's `origin` is `atlas_initiated`. In a chat,
  `Update item <its id>: Globex owes the renewal answer by Monday.` (`Updated that item.`): the
  history adds a `chat` revision, `origin` stays `atlas_initiated`, `goes` `Wake-up`, and made due
  it brings `Atlas's check` to Needs you. Use an item a Wake-up opened, not a seeded one (below).
- **Paused or stopped** (A16). In the item's chat, `Stop following item <id>.` (`Done: I've stopped
  looking at it for now.`) or `Pause item <id>.`: `monitoring` reads `stopped` or `paused`;
  `fixture comeback-due` on it then brings no new row.
- **Notifications off** (E6). `fixture writing-first '{"notifications_a_day": 0}'`, then a
  Comeback that speaks: its message is in the chat, and `notices` gains nothing.
- **Engine restarted** (B9). `fixture proactivity '{"enabled": false}'`, make an item due, `$V
  restart engine`, `doctor`: still no new row. `fixture proactivity '{"enabled": true}'`: exactly
  one new row and one message.
- **A check set while it worked** (`comeback-own-check`, the Wake-ups model's NoCheckDropped).
  New chat `Find me a hotel in Lisbon for 12-15 May. Check back in 30 minutes. When you come back,
  take your time and check again in 2 minutes.`, go Home, `fixture comeback-due` on its item:
  `fixture comebacks` shows the item's `next_check` two minutes on and its row `working`. Move the
  clock past it while the Comeback works (`fixture clock` `0.75`, `1.5`, `2.25`, `3`, 4 s apart):
  `due_in_seconds` negative, `goes` `Hold: its chat's turn … is running`. `fixture release-busy`,
  `see "Atlas wrote"` (`Looked at both rates again…`), wait 30 s: a second row runs a second
  Comeback and the chat shows `The Harbour dropped to €180…` under it. Before the fix the item's
  `next_check` read null (`the last check left no reason to look again`) and no second row came.
- **Past a busy model** (`comeback-own-check`, NeverStoppedByItsOwnCheck). New chat `Find me a
  flight to Porto on 12 May. Check back in 30 minutes. When you come back, tell me the news and
  check again in 45 minutes.`, then `fixture model-fails '{"status": 503, "words": "to look at
  the rates again"}'` (the Comeback's second call, after it set its check), go Home, `fixture
  comeback-due`: the row reads `working: waiting on provider`, then `see "Atlas wrote"`, the row
  `done, told: …`, `next_check` 45 minutes on, and the chat shows the news. Before the fix the row
  read `dropped: its Open item's Next check changed since` and the chat showed nothing new.
- **A cleared check, past a busy model** (`comeback-own-check`, NeverStoppedByItsOwnCheck). New chat `Find me a hotel in Lisbon for 12-15 May. Check back in 30 minutes. When you
  come back, clear the check and tell me the news.`, save `rpc session.history`, then `fixture
  model-fails '{"status": 503, "words": "waiting for the hotels to write"}'` (the Comeback's
  second call, after it cleared its check), go Home, `fixture comeback-due` on its item. Poll
  `fixture comebacks` every 5 s: the row reads `working`, then `done, told: …`; the item's
  `next_check` stays null; one `message` notice. Open the chat from the rail: the news shows under
  the question, and `session.history` gains one message of Atlas's. The Comeback's runs in the
  profile (`runs` joined to its row's task) end `waiting` on `provider`, then `answered`, and
  `task_fences` is empty. Before the fix the row read `dropped: its Open item's Next check changed
  since` within 5 s, `task_fences` held it with that reason, the item's history showed revision 2
  (`check_at` null) written by the Comeback's own task, and the chat showed nothing new.
- **Deleted mid-way, across a restart** (`comeback-deleted-restart`, NoCheckLeftBehind). New
  chat `Find me a quiet room in Faro for June. Check back in 30 minutes. When you come back, take
  your time.` (titled `Pilot outcome`), go Home, `fixture comeback-due`, wait for its row
  `working`, `fixture hold-cleanup '{"task": "<the row's task>"}'`. Delete the chat: `$V click
  button "Pilot outcome" --in navigation:Atlas --right`, `$V click menuitem Delete --exact`,
  `see "Delete this chat?"`, `$V click button "Delete chat" --exact`: the chat leaves the rail and
  the row reads `dropped: its chat was deleted`, the item still due, `goes` `Wake-up`. `$V
  restart engine`, `doctor`, wait 40 s: a new row of `kind` `event` and Needs you shows `Atlas's
  check` `Should Atlas follow this up now?`; `next_check` reads `check_reason` `its chat was
  deleted while Atlas came back there`. Before the fix nothing came: Needs you read `Nothing is
  stopping Atlas.` and the item stayed due with no row.
- **What a Comeback hears of lessons**. Before the chat, seed a "bring less" lesson
  (`lessons.edit(..., by="review")` from a script in the run's `evidence/`, run with `verify
  exec uv run python`) and `rpc bringing.set_level '{"level":"quiet","request_key":"q-1"}'`;
  then **Speaks**. `verify exec sh -c "uv run atlas trace export <the Comeback's run> > <run>/
  evidence/comeback-trace.json"` (`atlas trace list`, the newest `chat` run): its first call's
  `sent.tools` take no `quiet`, and its Task note carries the lesson, `A lesson can make you skip
  a marginal card, nothing else.` and Quiet's bar ending `Bring nothing else, …`, with no `set
  quiet`. A Wake-up's (`fixture connect`, `fixture quiet`) still offers `quiet` and is told to set
  it. Driven 2026-11-25, runs `2026-11-25-06-24-26-20` (before: told `set quiet` with no tool
  taking it) and `2026-11-25-06-27-56-20` (Linux container, scripted).
- **App restarted** (H7). `$V restart app`, `doctor`, open the chat from the rail: each Comeback's
  message is there once (`snapshot`, and one row per message in `fixture comebacks`).

Driven 2026-11-16 on Linux directly (DISPLAY :99, no container), scripted: runs
`2026-11-16-15-35-17-26339` (opens, speaks, silent, the toast and its Open, later check kept,
hold while busy, Atlas's own item, proactivity off and on, remind once, failure, stuck card and
Try again), `2026-11-16-15-46-30-32368` (draft, question, close, private words, a deleted chat),
`2026-11-16-15-56-12-2911` (remind once then silent), `2026-11-16-16-04-17-7152` (approval card
and Deny), `2026-11-16-16-07-15-8037` (hold while a question waits),
`2026-11-16-16-11-48-9317` (Stop), `2026-11-16-16-17-04-13587` (A11, A12, A16, E6, B9, H7,
`ask-checks` posted before a Comeback) and `2026-11-16-17-03-34-543` (A7, A9, the `ask me`
answer). Driven 2026-11-19 on Linux directly (Xvfb :161), scripted, before and after the Wake-ups
fixes (commit 241e5163): `2026-11-19-09-00-19-4362` with the fix taken back (the three cases
show their bugs) and `2026-11-19-09-08-11-12571` with it (a check set while it worked, past a
busy model, deleted mid-way across a restart). A cleared check, past a busy model,
driven 2026-11-19 on Linux directly (Xvfb :238), scripted: `2026-11-19-14-22-09-3778` with the
fix taken back (dropped, nothing new in the chat) and `2026-11-19-14-25-15-4791` with it (the
news in the chat).

## Gotchas

- A failed Comeback must show nothing in the chat (spec D1). Before 825dfc9cf it showed `Didn't
  finish` under the chat's last message until a later turn succeeded; not driven since the fix.
  Report what the chat shows, never work around it.
- A finished Comeback's row end says whether it spoke: `done, told: it said “…”` (seen in run
  `2026-11-16-17-03-34-543`); before ec0a36006 one that spoke read `done, nothing: <its words>`,
  as a silent one's did, so older evidence above reads that way.
- A draft or approval card left undecided does not hold a Comeback (spec B3a): a chat turn that
  raised one has ended, and the card's decision wakes a turn of its own. So after `Note the
  shortlist on the issue` the Comeback runs beside the pending card. Only a turn paused mid-run (a
  question, a sign-in) holds it: use `Ask me which one`.
- `ask-checks`, `hold-checks` and `stall-checks` ignore a Comeback's turn, so post them in any
  order. Their queued replies, like `wake-up-writes`', go with an engine restart.
- An item `seed-overdue-items.py` makes was written by no work that keeps a check's authority
  (`origin` none), so the first chat that writes it makes it that chat's: for A11 use an item
  `wake-up-writes '{"text": …}'` opened.
- The rail's chat menu opens on a right-click: `$V click button "<chat>" --in navigation:Atlas
  --right` (since 2026-11-19), then `menuitem Delete` and `Delete chat`. `Shift+F10` after a
  `click` on the row did not open it (focus moves to the composer).
- `hold-cleanup` holds only the pretend cloud computer's removal of the named task: a chat's
  deletion removes its tasks oldest first, so name the Comeback's task (its row's `task`) to stop
  the deletion after that turn's Stop. The hold lives in the engine's process: `restart engine`
  ends it, as a real stop does.
- Each `Check back in` item needs words of its own: words matching an open item's text open no
  new item (the turn still answers `Which should I go with?`). Check `fixture comebacks` after.
- The toast lasts a few seconds: click its `Open` in the next command after `see`.
- Not driven yet: a notification outside `writing_first.hours` (`fixture writing-first`, E4); a
  chat deleted while its Comeback runs (D8, `take your time` holds one); a draft's Send after a
  Comeback (C18); Activity (H4, formerly `What Atlas did`); a meeting's ask box (A8, no meeting in
  the container); two items of one chat, and two chats, due together (A14, A15: `fixture
  comeback-due` with no item makes them all due).
