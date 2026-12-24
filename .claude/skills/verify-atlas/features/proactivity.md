# Proactive cards

Atlas checks an observed change, prepares useful work privately, and uses a card for a result
or a blocking question (`AskUserQuestion`: options to pick, or the user's own words). Ordinary chat remains separate; preparing an email does not
send it or close a longer outcome.

## Sub-features

- `proactive-quiet` a valid signed changed event is investigated quietly with no card or chat.
- `proactive-context` current Linear and actual Gmail context precede private Open items.
- `proactive-question` an unsolicited pricing decision appears on its owning Needs you card, as options.
- `proactive-answer-resume` the card's answer resumes the same work to its result.
- `proactive-future-check` a concrete private outcome owns one future scoped check.
- `proactive-independent-completion` actual fresh completion evidence closes the same private outcome.
- `proactive-round-wake-up` the hourly Round finds an Open item needing work now and starts a Wake-up for it, whose card reaches Needs you with no Coordinator decision.
- `proactive-next-check-wake-up` an Open item's due Next check starts one Wake-up on the item, its card straight to Needs you as "Atlas's check", and Bring back on its ended card starts another now.
- `proactive-next-check-stall` a check whose run the engine stalled past its lease carries on to its end once the engine runs again, never left stopped with its item overdue.
- `proactive-checks-spread` many overdue Open item checks start a few at a time, the longest overdue first, and the user's chat message is answered meanwhile, never `Task queued. Atlas will continue when a worker is available.`
- `proactive-cards-log` each card of Atlas's own work on screen on Needs you or Home is reported seen once (rows half in view for a second in the focused window), and `atlas trace cards` lists every card Atlas brought on its own with its fate and the weekly number.
- `proactive-quiet-bounds` quiet is refused for a buyer's work, a floor card waiting anywhere in a Wake-up's work makes it ring, a lapsed lesson is off the page, and a Comeback is told the user went back to Balanced.
- `proactive-writing-first` what the user says in a chat about Atlas writing to them first ("you check in too much", "not before 9am") is saved as `writing_first:` in `home/config.yaml`; outside its hours rounds and overdue checks still run, and a card Atlas brought without the user in the turn (its own work's, a routine's, a check's) doesn't notify until they open.

## How to get to it (user POV)

- Needs you in the rail holds the question card. A question stops Atlas, so Home's `Needs you` section lists it too (row `Which pricing should the pilot proposal use?, needs your answer`, with `All 1`).
- A question card has its options as buttons, the last `Something else…` (it opens textbox `Your answer`), then `Not now` and `Stop`, with `Answer` only once `Something else…` is open (a pick answers on its own); no `Dismiss` (the card system's question card; [Atlas cards](./cards.md)). `AskUserQuestion` asks only with options since 2026-11-02, so a new card has no `Files for this question`; a question stored before then that asked for a file still shows it.
- A result is a row in Home's `Updates` (or `Since you were last here` when showing older unseen items; `Pilot proposal ready, new`) that opens its result card in place.
- Private outcome checks stay in Atlas's working document; user-facing questions and results stay on cards.
- A card Atlas withdraws itself leaves Home and waits in Activity's Dismissed list (`button "account and settings" --in navigation:Atlas` › `menuitem "Activity"`) with `Withdrawn by Atlas: <reason>` under its heading and `Bring back`.
- A Wake-up the hourly round started shows in Activity under `Behind the scenes` with `Started by the hourly round: <the round's reason>`.

## Driving it with atlas-verify

Preconditions:

- `up --fixture productivity` launches the real built desktop and real API with scripted model and
  provider transports. This verifies app/engine behavior, not live model judgment. Files are off
  on the Mac; no real account, credentials, provider effects or local document reads occur.
- `doctor` is green. `fixture` controls exist only in this isolated factory launch.
- `fixture connect` performs only the following named sign-in/binding preconditions. The fake Linear signs in as the run's user (`rep@verification.example`), so the sample world's Priya stays a customer.
- The same launch carries the card tour (`fixture cards`, `own-ask`, `own-stuck`, `own-result`): [Atlas cards](./cards.md). `fixture proposal` and each `own-*` event post to the same Linear issue (ENG-42), so drive each in a fresh run.
- Setup uses public `connection.start` then `/oauth/callback`: fake Google code
  `verification-google-code`, fake Linear code `code`. Read `state` from each returned URL.
  `fixture connect` does both sign-ins and then installs the run's protected fake signed callback
  binding (`fixture bind`) and waits for things to settle; no user action is bypassed.

- **Quiet.** `fixture quiet` posts the real signed public Linear callback; `fixture settle` waits for
  pending source receipts and actual tasks. `task.list` shows its tasks completed (three in run
  `2026-11-03-06-07-21-43335`); `execution.list` reads `cards: []` and `session.list`
  `sessions: []`. Capture Home screenshot/snapshot. Driven 2026-11-03, run
  `2026-11-03-06-07-21-43335` (scripted: real engine and UI, no live-model judgment).
- **Every row ends visibly**. After any scenario and `fixture settle`,
  `verify exec uv run atlas trace proactive --since 2h` prints each kept change with its end and
  run. After `quiet`, ENG-42's rows read `done, nothing: PRIVATE: no useful change; quiet is
  allowed.`; after `own-ask`, `done, asked: an answer to its question`, and once clicking Needs
  you's `Next month` (single-choice answers directly after the 5 s `Undo` countdown, with no
  `Answer` button) carries it on, `done, did it: Make a Linear issue: SSO plan for the Acme
  pilot…`; after `own-result`, `done, told: its card was shown`. The connections' own looks read
  `done, nothing: Connected source assessed quietly.` Driven 2026-11-15, runs
  `2026-11-14-23-15-10-20` (quiet), `2026-11-14-23-15-55-20` (own-ask) and
  `2026-11-14-23-20-26-21` (own-result), each fresh (Linux container, scripted).
- **One run per Open item.** `fixture connect`, `fixture proposal`, `fixture settle` (the pilot's
  item now cites ENG-42; its question waits on the user, which holds nothing). `fixture item-run`
  (its Wake-up holds mid-turn, so `fixture settle` would wait for it: read `rpc task.list`
  instead), then `fixture item-run-again`: `rpc task.list` shows the second
  Wake-up `ready` while the first is `running`, and the second's card already names the pilot's
  item (`verify exec sqlite3 … 'select open_item_id from execution_cards …'`). The user's chat
  still answers meanwhile (`fixture same-email`, then Home's ask `Email Priya that the Acme
  renewal is ready`). `fixture release-item-run`, `fixture settle`: both Wake-ups `completed`, the
  second's run after the first's (`runs.started_at`). Driven 2026-11-15, run
  `2026-11-14-21-53-34-169` (Linux container, scripted); the cards' financial research fails
  there, unscripted, which is the fixture's and not the case's.
- **Context and question.** `fixture proposal`, then `fixture settle`. `$V click button "Needs you"
  --in navigation:Atlas` (no `--exact`: the name carries a count), then `$V wait region "Which
  pricing should the pilot proposal use?" --timeout 120000`: top line `Linear · ENG-42`, link
  `Open in Linear`, its tag, its heading, `The 12-seat proposal outline is ready; only its pricing
  is open.`, options `Our current list price`, `Wait for my new pricing` and `Something else…`,
  then `Not now` and `Stop` (no `Answer`: a pick answers), and no `Files for this question`. Save
  screenshot/snapshot and read `execution.list`, `task.questions`, `routine.list`. `fixture
  evidence <path>` saves actual model inputs and provider requests: the tools run
  `ReadEmailThread`, `UpdateOpenItems` (`read`, then `write` of the item's block), then
  `AskUserQuestion`. Driven 2026-11-07, run `2026-11-06-20-15-59-21696` (scripted: real engine and
  UI, no live-model judgment).
- **Answer.** `fixture resume` prepares only the next scripted model responses. `$V click button
  "Our current list price" --exact --in "region:Which pricing should the pilot proposal use?"`
  (one click, no `Answer`): the card reads `Telling Atlas “Our current list price” in 5 s` with
  `Undo`. Wait for the region to go before `fixture settle`. Driven 2026-12-06, Linux run
  `2026-12-06-18-23-46-35`; before it, on main, run `2026-12-06-18-16-02-35` (the click only
  pressed the option and lit `Answer`).
  Then `$V click button Home --exact --in navigation:Atlas`: region `Updates` (`Updates 1`, `All`;
  or `Since you were last here` for older unseen items) holds row `Pilot proposal ready, new`;
  clicked, its card opens in place: the row reads its tag `Answer`, then `Linear · ENG-42`, link
  `Open in Linear` (`Open`), `Prepared at your current list price for 12 seats. Ready for your
  review; nothing sent. Customer acceptance remains open.`, `Task details` (plus a `Details`
  disclosure only when the card carries a figure or valuation assessment; no `Why` group), and
  top-level keys `More` (menu: `Not now`, `Pause`, `Stop`, `Stop bringing these`), `Dismiss`, and
  `Ask Atlas` (opens a new chat with the card attached; or `Open chat` once a chat is started from
  it).
  Before the answer, Home read `Atlas is stopped on 1 thing.` with the question under `Needs you` (historically `Stopping Atlas`); after it, `Nothing needs you right now.` Driven 2026-12-24, run `2026-12-24-17-06-55-35` (Linux container, scripted `fixture proposal` question card on Needs you) and 2026-11-13, run
  `2026-11-13-11-08-38-19` (Linux container, scripted), the question card's names too.
  Read `execution.list` and prove the task/card ID is unchanged. The card names the Open item it
  advances, as every card of Atlas's own work must (a card naming none is refused and the task
  fails). `fixture evidence`: `sent_messages` is `[]` and the last `UpdateOpenItems` call is a
  `write`. `home/memories/OPEN_ITEMS.md` holds the block `Progress the customer pilot through
  proposal and acceptance.` with `Tracking: active`, `Live card: card-… (result, expires <when>)`
  (the end of the user's working day) and `Decisions asked: "Which pricing …" (answered: Our
  current list price)`. Nothing was sent; the customer acceptance outcome remains pending. Driven
  2026-11-07, run `2026-11-06-20-15-59-21696` (scripted).
- **Future check.** Save `fixture evidence`: the successful Open items result keeps the item open
  with its current source references and originating task, and either a future check or
  `Next check: none (waiting for news)` (an item may wait for news since 2026-11-01). Private checks
  are intentionally absent from `routine.list` and Routines; do not invent an Open-item tile or
  second routine. In run `2026-11-03-07-54-05-97209` (scripted) `OPEN_ITEMS.md` read
  `Next check: 2026-11-04 13:25 (checked again)` with the decision recorded, and Routines was unchanged.
- **Independent completion.** `fixture complete`, then `fixture settle`. It changes the current fake
  provider evidence and posts another signed callback. The actual agent reads and resolves the same
  private outcome quietly: `fixture evidence` holds an `UpdateOpenItems` `close` call,
  `home/memories/CLOSED_ITEMS.md` holds `The proposal is prepared; customer acceptance remains
  pending.`, and `approval.list` holds no card. Read `execution.list` (no new bookkeeping card).
  `fixture read-private` can prepare a scripted ordinary chat inspection as a separate diagnostic
  after all no-chat evidence is saved; it is not needed for normal UI proof. Driven 2026-11-07,
  run `2026-11-06-20-15-59-21696` (scripted).
- **Open items, the card's buttons (proactivity rebuild).** In a fresh run, `fixture own-result`,
  `fixture settle`: Home's `Updates` row `Globex renewed for another year` opens its card, top line `Linear · ENG-42`, `Open`,
  `Answer`, `Nothing new was asked; the renewal stands as it was.`, `Task details`, top-level keys
  `More` (menu: `Not now`, `Pause`, `Stop`, `Stop bringing these`), `Dismiss`, and `Ask Atlas`
  (`Pause` and `Stop` appear in `More` only on a card whose Open item is open and followed;
  `Resume` and `Stop` once paused, `Resume` once stopped, none once the item closed). Until
  2026-11-11 it showed `Resume` instead (its item read `Tracking: stopped (The owning goal was
  stopped.)` right after the Wake-up), fixed with
  `docs/adr/2026-11-11-every-open-item-gets-its-check.md`; driven 2026-11-11, run
  `2026-11-11-10-37-18-20` (scripted).
  `home/memories/OPEN_ITEMS.md` holds its block (`Already told: <day> card: Globex renewed for
  another year`, `Live card: card-… (result, expires …)`). `Stop bringing these` toasts
  `Got it. Atlas won't bring cards like this.` and MEMORY.md gains `Stop bringing me cards like
  "Globex renewed for another year". (via linear.issue)` (or `Stop bringing me cards like "<title>".`
  plus origin details when available); `Pause` toasts `Paused. …`, the block reads `Tracking:
  paused (The user paused it.)` and `Next check: none (waiting for news)` (`open_items.monitoring`
  set to `paused`, so no due Next check wakes it); `Stop` reads `Tracking: stopped (The user
  stopped it.)`. Driven 2026-11-01, run
  `2026-11-01-14-46-53-60510` (scripted: real engine and UI).
- **Writing first** (`proactive-writing-first`, *live model*, plain run). Ask from Home `You check
  in too much.`, then `What's 15% of 240? Oh, and not before 9am please.`, then `Stop pinging me so
  often.`: each turn looks up `SetWritingFirst` (`task_steps`), and `home/config.yaml`'s
  `writing_first:` reads a lower `notifications_a_day`, then `hours` `09:00`-`20:00`, then a lower
  number again; MEMORY.md's Preferences gets no copy of them. With `09:00`-`22:00` saved, `Actually,
  not before 10am.` sends `{"hours": {"start": "10:00"}}` and keeps `22:00`; at 1 a day, `Stop
  pinging me so often.` sets 0 and the reply says cards from Atlas's own work notify only when
  urgent, while routines and follow-ups the user set up still notify within their hours (the
  reply's `notifications_a_day` is null with nothing saved, `default_notifications_a_day` apart,
  and at 0 its `at_zero` line tells Atlas to say both). Outside the hours and at 0, the user's ask
  on an Atlas card that then waits on them is still claimed at once: make a Finding straight in
  the profile (an `event` session, `tasks.begin` with trigger `event`, an `execution_cards` row
  with origin `event` and a `communication`, the task finished completed), open it on Home's
  `Updates`, click `Ask Atlas` (opens a new chat with the card attached), ask `Before you do
  anything, ask me whether this should go to Dana or to Priya.`, then switch to another chat at
  once (staying on the chat settles its notice): the run waits on `answer` and
  `task_notifications` has its `question` notice with `unasked` 0, `writes_first` 0, `device_id`
  set and `delivered` 1. Driven 2026-11-09, run `2026-11-09-15-39-44-55158` (DeepSeek; the reply
  at 0 without `at_zero` left the routines out or said "no routine pings at all", runs
  `2026-11-09-15-21-05-29861` and `2026-11-09-15-38-05-52623`). With nothing saved, `how often
  do you message me first?` in a fresh chat reads the setting and the reply says 10 is Atlas's
  default and that routines, Open item checks and cards posted in a chat aren't counted (the
  reply's `about_the_number` and `about_the_hours` lines); with 3 set it says 3 is the user's own.
  Driven 2026-11-10, run `2026-11-09-19-45-26-33527` (DeepSeek, three fresh chats and one with 3
  set; before those lines, run `2026-11-09-19-25-12-8211` named the default 1 time in 3 and once
  said routines count). Ask for hours that
  leave out now (`only between 9pm and 11pm`). Rounds and due Open-item checks still run then:
  track an Open item with a check, set its check overdue (`open_items.check_at` in the past, as
  `tests/api/test_rounds_close_the_day.strand` does), append `proactivity:` / `rounds:` /
  `every_minutes: 5`, `day_start_hour: 0`, `day_end_hour: 24` to `home/config.yaml`, and within
  one pass `next_check_wakes.start_due` dispatches an `atlas.check` observation in
  `proactive_observations` (`sqlite3 -readonly .verify/<run>/home/atlas.db`)—as a Comeback hidden
  turn in its chat for a chat-owned item, or a Wake-up (`trigger` `event`, `toolset` `wake_up`,
  `origin_kind` `check`) for other items, with no `open_item_checks` or `routine_runs` row. For
  the notice, make a routine run's stuck card straight in the profile
  (a script: `routines.save`, a `job` session and `tasks.begin`, an `execution_cards` row with
  origin `routine`, then `watched_stuck_cards.stick(..., TRY_AGAIN, ...)`), stay on a chat page
  (Home and Needs you show the card, and a card on screen settles its notice): `task_notifications`
  keeps it with `writes_first` 1, `device_id` empty and `delivered` 0; take the hours back in the
  chat (`any hour is fine`) and the desktop claims it within seconds (`device_id` set, `delivered`
  1). Driven 2026-11-09, run `2026-11-09-12-43-39-48122` (DeepSeek); the first version, which
  skipped round slots outside the hours, in run `2026-11-09-10-30-52-70046`.
- **Overdue checks spread out** (`proactive-checks-spread`, *scripted*, `up --fixture
  productivity`, in the container). `fixture hold-checks` holds every check's model call until
  `fixture release-checks` and scripts the chat's answer. `verify exec uv run python
  .claude/skills/verify-atlas/seed-overdue-items.py 8` makes eight items as first discovery kept
  them, 39 to 32 hours overdue, whose Wake-ups the next pass starts. Within a pass, `sqlite3
  -readonly` over `proactive_observations` (`source` `atlas.check`) joined to `tasks` shows the
  two most overdue `running` and no row yet for the other six (2 is a quarter of
  `execution.active_tasks`). From Home, `fill textbox "Ask Atlas" "Where is the Acme
  deal?"`, `press Enter`: `see "Acme signed the pilot on Tuesday."`. After `fixture
  release-checks` all eight complete, two at a time, in overdue order. Driven 2026-11-11, run
  `2026-11-11-12-26-50-20`; on the code before (6e39d484c), run `2026-11-11-12-25-16-20`, all
  eight started at once and the chat read `Task queued. Atlas will continue when a worker is
  available.`
- **A due Next check starts a Wake-up** (`proactive-next-check-wake-up`, *scripted*, `up --fixture
  productivity`, in the container). `fixture connect`, then `fixture ask-checks` (each check asks
  the user one question about its item), then `verify exec uv run python
  .claude/skills/verify-atlas/seed-overdue-items.py 3`. After `fixture settle`, `sqlite3 -readonly`
  over `proactive_observations` shows three `atlas.check` rows, `admitted`, each owning a task with
  `toolset` `wake_up` waiting on `answer` and a visible card of `origin_kind` `check` on its item;
  `open_item_checks` and `coordinator_reports` stay empty. Opening a card on Home shows `Atlas's
  check` and its question. `fixture clock '{"minutes": 1500}'` ends the three cards unanswered;
  Activity › Dismissed › `Bring back` on one shows the toast `Atlas is looking at … again`
  and a fourth row for that item (its why `The user brought back …`), its Wake-up waiting on a
  fresh card. Driven 2026-11-15, run `2026-11-14-22-49-22-20`.
- **A check outlives a stall** (`proactive-next-check-stall`, *scripted*, `up --fixture
  productivity`, in the container). `fixture connect`, `fixture stall-checks` (each check waits at
  its model call, then looks once in past chats), then `verify exec uv run python
  .claude/skills/verify-atlas/seed-overdue-items.py 1`. Once its `atlas.check` row's task is
  `running`, pause the engine past its 60-second lease: `verify exec bash -c 'kill -STOP <pid> &&
  sleep 75 && kill -CONT <pid>'`, the pid from `verify exec pgrep -f 'python3
  /repo/.claude/skills/verify-atlas/productivity-engine.py'`. After `fixture release-checks` the
  same task ends `completed` at a higher `epoch`, its second run `quiet`, the item's Next check
  none, and `verify exec uv run atlas trace why --source check` reads `done, nothing`. Driven
  2026-11-15, run `2026-11-15-17-51-51-19`; on the code before (9917ddbe7), runs
  `2026-11-15-17-40-38-20` and `2026-11-15-17-44-19-20` ended the task `stopped`, the row
  `dropped: stopped`, and left the item overdue with no row after it.
- **The round starts a Wake-up** (`proactive-round-wake-up`, *live model*, no fixture). Rounds
  run only in a plain run, and only in the user's day (08:00–20:00 hourly by default), so drive
  them on a kept profile whose `config.yaml` you can change: `DEEPSEEK_API_KEY=… $V up --keep
  rounds`. A round runs only with something to go over: an app that doesn't tell Atlas of its
  changes, or a standing check. With nothing connected, ask from Home in one message for a standing
  check ("every round, look over my Open items for anything due today that needs work now") and an
  Open item due within the hour with a made-up person ("I owe Dana Reyes (dana.reyes@example.com,
  Northwind Labs) the pricing deck and a cover email today by 8pm"): the chat calls
  `UpdateStandingChecks` and `UpdateOpenItems`, and `home/memories/HEARTBEAT.md` and
  `OPEN_ITEMS.md` hold them. Then append to `.verify/kept/rounds/home/config.yaml`:
  `proactivity:` / `rounds:` / `every_minutes: 5`, `day_start_hour: 0`, `day_end_hour: 24`
  (`RoundSettings`). The engine reads it on its next upkeep pass, so the current 5-minute slot's
  round starts within a minute, with no restart (a `down` and `up --keep rounds --no-build` in the
  middle of a round yields its run, which resumes: its trace shows `Atlas restarted before this
  step ran`). The day's first round waits for the morning brief only until two hours after
  `brief_morning_time` (06:00 by default), so a run after 08:00 isn't held. Proof, read with
  `sqlite3 -readonly .verify/kept/rounds/home/atlas.db` before `down --forget`: `rounds` has the slot
  and its task (`trigger` `round`, `toolset` `round`) and its note; `trace_tool_calls` joined to
  `runs` on that task shows `StartWakeUp` with the item's id, a one-sentence `why` and `sources`,
  answered `{"started": true, …, "task_id": …}`; `proactive_observations` has the start (`source`
  `atlas.round`, `origin_kind` `round`, the item and the why in `context_json`) owning a task with
  `trigger` `event`, `toolset` `wake_up` (run `surface` `wake`), and `coordinator_reports` stays
  empty. The Wake-up's card shows on Needs you and in Home's `Needs you` section (historically `Stopping Atlas` / `Holding Atlas's work up`); the next
  round's first message (`messages.api_content` of its session) carries `Wake-ups the rounds started
  that began, ended or changed since the last round` with the item, the why and where it stands.
  After the card's answer, Activity › `Behind the scenes` has the result row `Started by the
  hourly round: <the why>`. A check set for a later time ("set its next check for 7:44pm") is
  dispatched when due by `next_check_wakes.start_due` as an `atlas.check` observation—a Comeback
  hidden turn for a chat-owned item or a Wake-up (`trigger` `event`, `toolset` `wake_up`,
  `origin_kind` `check`) for other items, with no `open_item_checks` or `routine_runs` row—and
  shows in the next round's `Other Wake-ups and Open item checks`. Driven 2026-11-05, run `2026-11-05-13-53-24-25034` (setup chat in run
  `2026-11-05-13-51-19-23119`), DeepSeek: all of it; the check ended quietly, so its report to the
  Coordinator wasn't seen.
- **A restart counts a source's 15 quiet minutes again.** `fixture connect`, `fixture settle`,
  `fixture linear-down` (Linear answers 503), `fixture quiet`: `rpc source.list` reads Linear
  `interrupted` ("Linear refused it: Linear is unavailable."), Needs you shows no card yet. Stop
  only the engine (the owned-engine restart of [onboarding](./onboarding-and-takeovers.md)), wait
  more than 15 minutes, start it again on the same profile and port (a fresh fixture, whose Linear
  is up): no "Atlas stopped watching Linear" card is ever made (no such task in the profile),
  Linear reads `monitoring` again. The restarted fixture's Google no longer knows the run's
  sign-in, so "Google stopped letting Atlas in" shows, and the retried ENG-42 event finds no
  scripted reply; both are the restart's, not the case's. Driven 2026-11-09, run
  `2026-11-08-21-05-07-588` (Linux container, scripted).
- **Several emails on one thread, and a routine's reply there.** `fixture connect`, `fixture
  settle`, `fixture thread-email` (Dana's first email on `burst-thread`, its Wake-up held on its
  model call), `fixture thread-more` (two more emails there): `verify exec sqlite3` on
  `proactive_observations` joined to `tasks` shows three rows and two tasks, the second and
  third email on one `ready` task with no run. `fixture thread-routine`, then `rpc routine.save`
  with the instruction it prints and `rpc routine.run`: `trace_tool_calls` holds the routine's
  `DraftExternalMessage` refused with "other work of Atlas is working on thread burst-thread",
  and `approval.list` is empty. `fixture thread-release`, `fixture settle`: each task ran once,
  `fixture evidence` holds the shared run's Task note `arrived_with` naming "Edits from our legal
  team" and never "The third email had a Wake-up of its own.", and `approval.list` holds the
  routine's one draft to Dana. Driven 2026-11-16, run `2026-11-16-11-07-51-20`, Linux container
  (scripted).
- **An email with a logo inside its HTML reaches Atlas.** `fixture connect`, `fixture settle`,
  `fixture logo-email` (the corpus's Outlook reply whose signature logo is shown by `cid:`, then
  Gmail's notice), `fixture settle`. `verify exec sqlite3` on the profile: `proactive_observations`
  holds `mail.changed` `logo-thread-1`, admitted, its `context_json` carrying "Procurement has
  signed off" and no `cid:` or `MsoNormal`, its Wake-up `completed`; `source_positions` mail has
  no `problem`; `engine.log` has no "Source observation failed". On main before the fix, the same
  steps left no observation, the mail position at "This source check failed; Atlas will retry."
  and "Object of type bytes is not JSON serializable" 41 times in a minute. Driven 2026-11-11,
  runs `2026-11-10-20-09-10-20` (fixed) and `2026-11-10-20-07-16-20` (main), Linux container,
  scripted.
- **A comment on a shared document reaches Atlas** ([live_drive.py](../live_drive.py), the live
  fixture's shared document, here on the scripted model: no Decision model, so every change wakes
  Atlas). `fixture connect`, `fixture settle`, `fixture doc-watch` (Dana's proposal in the user's
  Drive; `'{"comments": 120}'` puts 120 older open comments by Sam on it first), then check with
  `verify exec sqlite3` that `source_positions` has `google:eeee…:my-drive` with marker `1` before
  any change. Changes: `fixture doc-comment`, `doc-typo` or `doc-ask-in-text`, each taking
  `'{"fail_once": true}'` (Drive answers the document's next comments list with a 500). Read
  `proactive_observations` (source `google.drive`): `new_comments` holds Dana's comment ("mentions
  you"), and `fixture evidence` the Drive requests in order and the Wake-up's model input.
  - *Past Drive's first page:* `doc-watch '{"comments": 120}'`, `doc-comment`. The one
    observation's newest kept remark is Dana's, `more` 111, and each comments list asks for
    `pageToken=100` too; the Wake-up's input holds her ask. On an older main the newest was
    "Note 99 on the scope.", no request had a `pageToken` and no model call held the ask. Driven
    2026-11-25, runs `2026-11-25-17-14-31-35` (fixed) and `2026-11-25-17-16-26-35` (main), Linux
    container, scripted.
  - *A comments list that fails once:* `doc-watch`, `doc-typo` (one observation, no comments),
    `doc-comment '{"fail_once": true}'`. Drive's change page 2 is read twice, its first comments
    list failing, and one second observation holds Dana's comment as new since the last read; the
    feed's marker moves to `3` with no `problem`. On main the page was read once, the comment-only
    change matched the version Atlas had and was dropped: one observation, no model call holding
    the ask. Driven 2026-11-25, runs `2026-11-25-17-15-35-35` (fixed) and `2026-11-25-17-16-54-35`
    (main), Linux container, scripted.
- **The Cards log and Seen** (`proactive-cards-log`). `up --fixture
  productivity` (no `fixture connect` needed), then `verify exec uv run python
  .claude/skills/verify-atlas/seed-cards-log.py` (eight Wake-ups of Atlas's own work started by
  emails, each holding a draft, a Finding `Wingtip raised a Series B`, and an email left asleep
  that the user answered: a miss) and `reload`. Home shows `Needs you` (historically `Stopping Atlas`) with three of the
  eight drafts and `Updates` with the Finding: a few seconds later `verify exec sqlite3 -readonly
  .verify/linux/<run>/home/atlas.db 'select card, card_id from card_seen'` holds exactly those four.
  Needs you opens the first draft with four rows under it: two more are seen, the half-shown row
  isn't. `Discard` in `region:Email priya@acme.com`, then `Not now` in the next open card (each
  moves the list up, so the row that comes fully into view is seen), then Home before the last row
  shows. `verify exec uv run atlas trace cards --days 1`: the miss, the Finding `waiting` (still on
  Home), Priya `dismissed in 37s`, Sam `set aside`, the seen drafts `waiting`, and the one never
  shown `not seen`; `brought 9, seen 8`. Driven 2026-11-19, run `2026-11-19-12-59-31-21` (Linux
  container, scripted: real engine and UI, no live-model judgment). A card's fates over days
  (seen and left, never seen, a reply after a send) come from the store's clock, not the window's:
  `tests/store/test_cards_log.py`.
- **Acted on counts only seen cards that asked** (`proactive-cards-log`). `up --fixture
  productivity`, `verify exec uv run python .claude/skills/verify-atlas/seed-acted-on.py` (a draft
  seen and sent, a Finding seen and discussed, a draft sent never seen), `reload`: `rpc
  bringing.read`'s `week` reads `brought: 3, seen: 2, acted_on: 1` (Settings › `What Atlas brings`
  no longer renders a `This week` region) and `atlas trace cards --days 1` reads `Acted on 1 of 1
  seen that asked something (100%)`. Before
  the fix it read `acted on 3` and `(300%)`. Driven 2026-11-21, runs `2026-11-21-17-25-56-24`
  (before) and `2026-11-21-17-34-32-20` (Linux container, scripted).
- **Stop bringing these when memory refuses the rule.** In the same run, `verify exec uv run python
  .claude/skills/verify-atlas/seed-memory-full.py` (Preferences until even a short line is
  refused `full`), then on Home the seeded `Wingtip raised a Series B`, `Dismiss`, `Stop bringing
  these`: the row says `Atlas couldn't keep that. The card stays dismissed.`, `card_dismissals`
  keeps no reason for it and MEMORY.md no rule. Before the fix the row read `Atlas hit an internal
  error.` and the reason was `stop_bringing`. Same runs.
- **Stop bringing these on a card group of two works** (all or nothing). `up --fixture
  productivity`, `verify exec uv run python .claude/skills/verify-atlas/seed-two-works-group.py`
  (one Wake-up session whose two tasks, each its own work, drafted to dana@northwind.io on one
  account, the second work headed so memory's threat scan refuses its rule; and the user's own
  rule for `Globex renewed for another year`), `reload`: Needs you shows one group `2 emails to
  send`. `Dismiss all`, then at once `Stop bringing these` (`--exact`; the reasons stand 8 s):
  `Atlas couldn't keep that.`, Preferences in `home/memories/MEMORY.md` still only the Globex
  rule, and `card_dismissals.reason` NULL for both drafts. With both headings ones memory keeps
  (edit `HEADINGS` in a copy), both rules land and both reasons read `stop_bringing`. Before the
  fix the first work's rule stayed with no reason. Driven 2026-11-25, runs
  `2026-11-25-06-24-26-20` (before, at ddd8f3109) and `2026-11-25-06-27-56-20` (Linux container,
  scripted).
- **A failed yes isn't tried once its item moved on** A fresh `up --fixture productivity`, `fixture connect`, `fixture own-reply`,
  `fixture settle`, `verify exec uv run python .claude/skills/verify-atlas/seed-failed-yes-item.py`
  (the Open item the reply's work is on, citing `pilot-thread`), `fixture refuse-send-to
  '{"to":"customer@example.test"}'`, `Send` on Needs you: `Didn't send`, `failed_yeses` `due`.
  The work card's Pause (`rpc execution.attention '{"task_id":"<work>","action":"pause_tracking",
  "request_key":"pause-1"}'`, the card itself not being on screen), `fixture clock
  '{"minutes":17}'`, `fixture settle`: the row is `not_tried`, `fixture evidence` lists one Gmail
  send (the refused one), the card keeps `Try again`, and OPEN_ITEMS.md's Decisions asked ends
  `Atlas didn't try it again: Atlas no longer follows its Open item`. Before the fix the row went
  `went`, a second send went and the line read `Atlas tried it once more … and it went`. Driven
  2026-11-21, runs `2026-11-21-17-30-04-20` (before) and `2026-11-21-17-35-45-20` (Linux
  container, scripted). News on the item can't be driven here: the fixture's Gmail tells the
  engine of no new email (`fixture newer-email` adds none to `proactive_observations`), so news
  is `tests/api/test_when_a_yes_fails.py`'s.
- **The Lessons review** (`proactive-lessons-review`). `up --fixture
  productivity`, `fixture connect`, then `verify exec uv run python
  .claude/skills/verify-atlas/seed-lessons.py` (five CI failure emails from GitHub, one a day for
  five days on five pull requests, each with a draft the user saw an hour after it came and left).
  `fixture lessons-review '{"threads":"ci-pr-","words":"CI failure mail from GitHub: bring
  it quietly."}'` scripts the next review's answer: one bring-less add citing every card whose thread
  starts `ci-pr-` (it prints the ids, `c1`…`c5`). `verify exec uv run atlas lessons review` makes
  the job due; within a second `verify exec sqlite3 -readonly .verify/linux/<run>/home/atlas.db
  "select status, summary from job_runs where job_id='lessons.review'"` reads `ok` with `"asked":
  1, "kept": 1`, `home/memories/LESSONS.md` holds the line under `## Bring less or quietly` with
  `seen=5 acted=0` and the five real card ids (code's count, not the model's), and
  `lessons.jsonl` one `add` by `review`. Activity's header reads `Nothing new today.` (the
  review is learned, never an action; before 2026-11-25 it read `Today Atlas took 1 action.`) and
  its `Behind the scenes · 1` opens to `Atlas went over what it brought this week: 1 lesson
  added`, which opens Settings › `What Atlas brings`; `rpc trail.list` reads `today.did` 0 and
  one `learned` record linking `settings`, tab `bringing`. Home and Needs you show only the five
  drafts, and no notice was made. Driven 2026-11-25, runs `2026-11-25-12-51-44-35` (before) and
  `2026-11-25-12-53-35-35` (after). A second `atlas lessons review` asks again, gets the fixture's
  empty answer and writes nothing. Driven 2026-11-19, run `2026-11-19-14-03-51-18` (Linux
  container, scripted: real engine and UI, no live-model judgment; the model's judgment is
  `evals/lessons/`).
- **The one-time Eager offer** (`proactive-eager-offer`). `up --fixture
  productivity`, then `verify exec uv run python -c "from atlas.memory.store import MemoryStore;
  MemoryStore().add('memory', 'Wants Atlas to be more proactive and flag more on its own.',
  'preferences')"` (an old general ask for more, saved before such a save was refused) and
  `verify restart engine`. Needs you shows one `lessons.offer` card, `You asked me: "Wants Atlas
  to be more proactive and flag more on its own." Bring you more, on Eager?`, its body `Sets` /
  `What Atlas brings you`, `Eager`, and `Your Preference leaves, since the level says it.` (no
  `Nothing changes until you press it.` line), keys `Not now` and `Set to Eager`; the level stays
  Balanced and the line in Preferences. Another `restart engine` makes no second card. `Set to
  Eager`: `home/config.yaml` reads `bringing: "eager"`, Preferences is empty, Settings › `What
  Atlas brings` selects `Eager` in the `Cadence` control (`Quiet` / `Balanced` / `Eager`, with
  the daily cap in the separate `Hours & daily cap` row: `aria-label="Notifications a day"` +
  `/day`), and Activity lists `Set what Atlas brings you to Eager` on your yes. `Not now`
  instead, then `restart engine`: no offer again, the level Balanced, the line kept. A level saved
  in `config.yaml` (even Balanced) gets no offer. Driven 2026-11-25, runs
  `2026-11-25-12-53-35-35` (offer, a second start, yes) and `2026-11-25-12-57-26-35` (Not now,
  restart); before, run `2026-11-25-12-51-44-35` made no offer and kept the line (Linux
  container, scripted).
- **Misses into the noise eval** (`trace-misses`; an Admin's command, nothing on screen). After
  the Cards log's seed, `verify exec uv run atlas trace misses --days 28 --out
  .verify/linux/<run>/evidence/misses.json`: one case `miss-<row>`, mail from the CFO, "The user
  handled it themselves within 1 hour", its thread holding the seeded words, no `missing`, and the
  scrub line. `verify exec uv run python -c 'from evals.noise.gate import load; …'` on the file
  reads one `wake` case. On the Mac, `TYPESAFE_API_KEY=… uv run python -m evals.noise.gate --cases
  <file> --case <id> --repeat 5` runs it on the real Decision model; the seed's asleep verdict is
  made up (its scores are empty), so the real model waking is expected. Move the result the gate
  writes under `evals/noise/results/` out of the repo. Driven 2026-11-19, run
  `2026-11-19-14-40-29-20` (Linux container, scripted), the live gate on the Mac: woke 5 of 5.
- **Lessons offers** (`proactive-lessons-offer`). One offer a run, so one
  run each. `up --fixture productivity`, `fixture connect`, then `verify exec uv run python
  .claude/skills/verify-atlas/seed-lessons.py dana` (eight replies to Dana Lee, each seen and sent
  as Atlas wrote it) and `fixture lessons-review '{"offer":{"kind":"send_without_asking",
  "threads":"dana-"}}'`, or `seed-lessons.py ci-weeks` (six CI failure drafts over two weeks, seen
  and left, and the "bring less" lesson they hold up already in `LESSONS.md`) and `fixture
  lessons-review '{"offer":{"kind":"stop_bringing","threads":"ci-pr-","line":"CI failure
  mail from GitHub: bring it quietly.","what":"CI failure mail from GitHub"}}'`. Needs you shows no
  offer until `verify exec uv run atlas lessons review`; then one card (`rpc approval.list`, kind
  `lessons.offer`) whose heading says what Atlas noticed and what the yes does ("You sent my last
  8 emails to Dana Lee as I wrote them. Send emails to Dana Lee without asking me?"), its body
  where the change goes and the exact words (no `Nothing changes until you press it.` line), its
  yes `Allow without asking` or `Stop bringing` (after a yes: `Allowed without asking`, `Stopped
  bringing`). The yes adds `Send emails from me@example.com to dana@globex.com
  without a draft card` to `rpc auto_review.read`'s `allow_automatically` (source `card`), or
  writes `Stop bringing me cards like "CI failure mail from GitHub".` under Preferences in
  `home/memories/MEMORY.md` and empties `LESSONS.md` (`lessons.jsonl`: a `remove` by `offer`). No
  notice is made. Driven 2026-11-19: Send these without asking, run `2026-11-19-15-34-16-20`
  (the rule also in Settings › Auto-review); Stop bringing these, run `2026-11-19-15-36-27-20`
  (Linux container, scripted: real engine and UI, no live-model judgment; which offer the model
  picks needs the live model). The card's keys are `Not now` (its no: never offered again) and
  its yes, with no `Deny`. A review that rewords the lesson and offers on its new words, as the
  live model does: add `"threads":"ci-pr-","replaces":"CI failure mail from GitHub: bring it
  quietly.","words":"<new words>"` beside the offer, whose `line` is the new words; the job reads
  `"kept": 1, … "offered": 1` and the yes removes the reworded line. `seed-lessons.py still-want`
  with `{"offer":{"kind":"still_want","threads":"ci-pr-","line":"Tell me about every CI failure
  on my pull requests."}}` makes "Still want these?", whose heading quotes the line with one full
  stop. Driven 2026-11-20, runs `2026-11-19-19-13-05-20` and `2026-11-19-19-14-00-20`.
- **The Send offer's yes lets Atlas's next draft go.** As above with `seed-lessons.py dana-reyes`
  (Dana Reyes on the run's own Google account), the review, and `Allow without asking` on the
  offer (`rpc auto_review.read` lists the rule, source `card`:
  `Send emails from rep@verification.example to dana@northwind.io without a draft card`). <!-- allow-word: rep -->
  Then `fixture dana-again` (Dana writes on a new thread;
  its scripted Wake-up calls DraftExternalMessage and Auto Review allows it, citing the rule) and
  `fixture settle`: `rpc approval.list` holds no card, the draft's row in `approvals` is `sent`
  with no `decided_by`, and Home's `Updates 1` reads `Emailed dana@northwind.io: Re: Pilot, one more
  question` with `Allowed by your rule “Send emails from …”`. Without the rule (a fresh run,
  `fixture connect`, `fixture dana-again`) the draft waits on Needs you and its notice rings
  (`task_notifications`). Driven 2026-11-20, runs `2026-11-19-19-17-27-20` and
  `2026-11-19-19-19-57-20` (Linux container, scripted).
- **A private-file link in a covered draft's subject keeps its card.** With the rule for Dana saved
  (`rpc auto_review.add_rule '{"text":"Send emails from rep@verification.example to dana@northwind.io without a draft card","kind":"allow_automatically","request_key":"rule-dana-1"}'`), <!-- allow-word: rep -->
  `fixture dana-again-linked` (the same draft, its subject `Pilot deck https://docs.google.com/…`)
  and `fixture settle`: the draft waits, `pending` in `approvals` with no `decided_by`, Home reads
  `Atlas is stopped on 1 thing.` with `Reply to Dana Reyes`. Driven 2026-11-20, run
  `2026-11-19-20-16-34-20` (Linux container, scripted). The same with `fixture
  dana-again-bare-link` (its body links `docs.google.com/…` with no scheme) and `fixture
  dana-again-signed` (the run's Gmail signature links a Drive file): each waits, and
  `fixture evidence` holds no Auto Review call for it. Discard each before the next, and run a
  case that should reach Auto Review in a fresh run: a kept draft leaves its scripted review
  answer queued for the next call. Before the fix both went as Results. Driven 2026-11-22, runs
  `2026-11-21-19-30-03-20` (before) and `2026-11-21-19-51-05-20` (Linux container, scripted).
- **A To joining many people with ";" keeps its card.** Drafts off on the Gmail send (`rpc
  permission_levels.set '{"connection_id":"<google>","action":"SendEmail","drafts_off":true,
  "request_key":"drafts-off-1"}'`), then `fixture dana-again-many` (one To entry of fifteen joined
  by ";") and `fixture settle`: the draft waits on Needs you with `Send without a draft` shown,
  `pending`, no Auto Review call. Before the fix the floor counted one person, Auto Review allowed
  it, and only the approval desk's address check refused it as it sent (`CardRefused … isn't an
  email address` in `engine.log`), leaving the card. Driven 2026-11-22, runs
  `2026-11-21-19-30-03-20` (before) and `2026-11-21-19-52-58-20`.
- **A failed invite isn't tried once its meeting began.** A fresh run, `fixture connect`, `fixture
  own-invite` (Atlas's own work invites the customer to a call ten minutes from the engine's
  clock; Auto Review holds it), `fixture settle`, `seed-failed-yes-item.py` (it takes the invite),
  `fixture refuse-invites '{"status":403}'`, `Book` on the card: `failed_yeses` `due`. `fixture
  refuse-invites '{"status":null}'`, `fixture clock '{"minutes":17}'`, `fixture settle`: the row is
  `not_tried`, `fixture evidence` lists no calendar change, the card reads `Didn't book`, and
  Decisions asked ends `Atlas didn't try it again: the meeting's time has passed`. Before the fix
  the row went `went` and the invite went for a call already under way. Driven 2026-11-22, runs
  `2026-11-21-19-30-03-20` (before) and `2026-11-21-19-52-58-20`.
- **A draft brought quietly.** `fixture podcast-quiet` (a podcast host's invitation; the fixture
  writes the lesson to bring these quietly first, since quiet with no lesson and no Quiet level is
  refused; its scripted Wake-up drafts the reply with `quiet`), `fixture settle`: Needs you shows `Reply to Maya Chen`
  with `Send`, `card_quiet` holds the Wake-up's card with its reason, `task_notifications` is
  empty, and the draft step's result ends `It arrives quietly on Needs you, with no notice.`
  Driven 2026-11-20, run `2026-11-19-19-17-27-20` (Linux container, scripted; whether the live
  model sets `quiet` under a lesson needs the live model).
- **Quiet never holds for a buyer, nor past a floor card** ([quiet_cards.py](../quiet_cards.py);
  each writes a Bring less lesson about CI failure mail, so quiet has a reason). After `fixture
  connect`: `fixture buyer-quiet` (Priya Shah asks what 40 seats cost; the fixture runs no
  Decision model, so her email's verdict, `buyer` 0.95, is written as her Wake-up's first call is
  answered; its draft says `quiet`), `fixture settle`: the first draft step's result is the error
  `quiet isn't for this card: its work is a buyer's…`, the same draft follows without it, Needs
  you shows `Reply to Priya Shah`, `card_quiet` is empty and `task_notifications` holds the
  Wake-up's notice. `fixture quiet-then-pay` (a renewal invoice; the Wake-up drafts a quiet reply,
  then a computerUse Subagent presses `Pay $1,200` on the pretend cloud computer, whose card waits
  in the Wake-up's chat), `fixture settle`: Needs you shows `Pay the Northwind renewal, $1,200`
  over `Reply to Northwind Billing` (open, its about line reads `billing.northwind-saas.example ·
  Gmail · Your Northwind renewal invoice · Open` and each row `Gmail · Your Northwind renewal
  invoice`, its charge reads `Shop billing.northwind-saas.example`,
  `Amount $1,200`, `Page total $1,296.00`, `Pay with Not known`, and `passkey.begin` on it signs
  `"amount":"$1,200"`), the draft's result says `It arrives quietly`, yet
  `card_quiet` holds no row for that Wake-up and `task_notifications` holds its notice. Read both
  with `verify exec sqlite3 -readonly <profile>/atlas.db "select * from card_quiet; select
  task_id,kind,unasked from task_notifications"`. Driven 2026-11-21, run `2026-11-21-18-11-51-19`;
  before the fix each card stayed quiet with no notice (run `2026-11-21-18-05-56-20`).
  `fixture quiet-then-pay-now` is the same for Contoso, whose button says only `Pay now` beside
  `Total due today $1,296.00`: its charge reads `Amount $1,296.00` with no `Page total`, and
  `passkey.begin` signs `"amount":"$1,296.00"`. `fixture quiet-then-pay-unread` is Fabrikam's
  `Pay now` page with no total: its card shows `Shop billing.fabrikam-saas.example` and `Atlas
  couldn't read how much this pays, so you can pay it on the page yourself.` with only `Not now`
  and `Discard` (no `Pay now`), and `passkey.begin` and `approval.decide` refuse with that
  sentence; the pretend computer's `cloud_computer_paths` (`fixture evidence`) hold one
  `/parked/send`, Northwind's. `fixture quiet-then-cancel` is Adatum's page, where the helper
  presses `Cancel subscription` (`Renews Friday at $1,200 a year` beside it): Needs you shows
  `Cancel the Adatum subscription`, its charge only `Shop billing.adatum-saas.example` (no
  `Amount`, `Page total` or `Pay with`), its main key `Cancel subscription`; pressed it still asks
  for the passkey (in the container: `This computer can't hold a passkey yet…`), and approved
  through `rpc` with a stand-in passkey (`passkey.register`, `passkey.begin`, `approval.decide`
  with the signature, as `tests/api/rpc.py` signs) it reads `sent`, Action updates `Cancelled
  subscription`. The scenarios run side by side in one run. Driven 2026-11-26, run
  `2026-11-26-20-18-36-35`; before, the unread card offered `Pay now`, the cancel read `Amount
  Not known`, `Page total $1,200`, `Pay with Not known`, and every about line `Gmail` alone (runs
  `2026-11-26-20-07-12-35` and `2026-11-26-20-10-05-35`). Pay amounts driven 2026-11-25, runs
  `2026-11-25-07-11-07-19` and `2026-11-25-07-13-46-20`; before, both signed `Not known` (run
  `2026-11-25-06-55-25-19`).
- **A payment's tag** ([pay_tags.py](../pay_tags.py)). After `fixture
  connect`: `fixture pay-late-fee` (Tailspin's renewal invoice; a computerUse Subagent presses
  `Pay $1,200`, and the card's money research says Save, the $45 late fee paying by Friday
  avoids) and `fixture pay-says-grow` (Litware's, whose research says Grow at $1,200 first and,
  sent back, Answer), `fixture settle`. Needs you reads `$45 rides on them`, Tailspin's card
  `$45 Save`, and Litware's row no money, its open card `Answer`; `financial.summary`'s `in_play`
  is one Save of 4500 cents, and the research's tool result in `messages` reads `A payment is
  never Grow`. Before the fix Litware read `$1,200 Grow` and the header `$1,245`. Driven
  2026-11-25, runs `2026-11-25-12-49-52-35` (before, PR 475's engine) and
  `2026-11-25-12-51-00-35` (Linux container, scripted: the research's answers are the fixture's).
- **A miss two days old keeps its words.** In the same run, `verify exec uv run python
  .claude/skills/verify-atlas/seed-old-miss.py` (an email left asleep two days ago that the user
  answered 30 hours later, one merely handled beside it, then the store's upkeep once): it prints
  `context_kept` 1 for the asleep one and 0 for the other, and `atlas trace misses --days 28`
  writes one case whose thread holds the CFO's words and whose `missing` is empty. `rpc
  rep.forget '{"request_key":"forget-1"}'` leaves no `proactive_observations` row holding them. <!-- allow-word: rep -->
  Before, the case said `the store keeps them a day` and carried no words (same runs).
- **A lapsed lesson is off the page.** `fixture lapsed-lesson` writes a fresh CI lesson and a
  Recruiter one last checked 40 days ago; Settings › `What Atlas brings` lists only the CI line
  under `Learned` (the inner list's `aria-label` is `What Atlas noticed`), while
  `home/memories/LESSONS.md` still holds both. Driven
  2026-11-21, run `2026-11-21-18-11-51-19`; before, both showed (run `2026-11-21-18-05-56-20`).
- **A Comeback is told the user went back to Balanced** ([Comebacks](comebacks.md)): a chat's
  `Find me a hotel in Lisbon. Check back in 30 minutes. When you come back, tell me the news and
  check again in 30 minutes`, `Quiet` on the page, `fixture comeback-due`, then `Balanced` and
  `fixture comeback-due` again. `message_notes` of that chat: the first Comeback's note holds
  `The user set Atlas to Quiet`, the second's `back to Balanced`. Driven 2026-11-21, run
  `2026-11-21-18-11-51-19`; before, the second note said nothing (run `2026-11-21-18-05-56-20`).
- **A page of mail too slow for one check is read across checks.** `fixture connect`, `fixture
  settle`, `fixture slow-mail-page` (40 emails at once, each Gmail read taking a second,
  then Gmail's notice); wait two minutes. `verify exec sqlite3` on the profile:
  `proactive_observations` holds 40 `mail.changed` rows `slow-thread-0` to `-39`, one each, in two
  checks of 20 (grouped by `received_at`); `source_positions` mail has no `cursor` and no
  `problem`; `engine.log` has no "was cut off". On main before the fix, the same steps left no
  observation and the mail position at its old marker with "This source did not answer; Atlas
  will retry." and nothing in the log. Driven 2026-11-25, runs `2026-11-25-08-01-31-35` (fixed)
  and `2026-11-25-07-58-30-35` (before), Linux container, scripted.
- **A quiet Gmail is read anyway, and an hour unread is a Stuck card.** `fixture connect`,
  `fixture settle`, `fixture gmail-push` (Gmail bound to a push door no notice comes through; its
  watch reads the mail once). `verify exec sqlite3` on the profile: `source_positions` mail rests
  (`next_at` 253402300799) at its first read. `fixture clock '{"minutes": 16}'`: within seconds
  mail's `last_observed_at` moves to the engine's new time and `source_wakes` mail reads
  generation 1, acknowledged 1, with no notice sent. `fixture gmail-down`, `fixture clock
  '{"minutes": 80}'`: Needs you shows "Atlas stopped watching Gmail" under Google, its need line
  "Press Try again so Atlas reads Gmail now: it hasn't managed to for over an hour.", its Details
  "<address>: Atlas hasn't read Gmail for over an hour: … Atlas keeps trying; Try again reads it
  now."; `rpc source.list` reads Gmail
  `interrupted` with the
  same words; `source_positions` holds `unread:mail`; `engine.log` holds one "Gmail of a google
  connection hasn't been read for 64 min" (or 65). `fixture gmail-up`, then Try again on the
  card: it leaves Needs you, `unread:mail` is gone, Gmail reads `monitoring`, and the log line is
  still there once. On the branch's
  base before the change, the same steps left mail at its first read, no wake, Gmail
  `monitoring`, Needs you empty and nothing in the log. Driven 2026-11-25, runs
  `2026-11-25-08-21-18-35` (after) and `2026-11-25-08-24-44-35` (before), Linux container,
  scripted; Details' wording last driven 2026-11-25, run `2026-11-25-11-57-06-35`.
- **Mail nothing tells Atlas about is read every three minutes**. The run has no route
  broker, as a Self-hosted Atlas hasn't. `fixture connect`, `fixture settle`. `verify exec
  sqlite3` on the profile: `source_positions` mail's `next_at - last_observed_at` is 180, not
  253402300799. `fixture unannounced-email` (Dana's "Where should the pilot invoice go?", with no
  notice): `proactive_observations` has no `mail.changed` row yet. `fixture clock '{"minutes":
  4}'`, `fixture settle`: the row `unannounced-thread-1` is admitted, the mail rests 180 again,
  and Needs you holds "Reply to Dana Reyes" (Gmail · Where should the pilot invoice go?) waiting
  for Send. Driven 2026-11-30, run `2026-11-30-09-57-04-35`, Linux container, scripted.
- **Cleanup.** `down --run <id>` stops only this run's owned process groups and deletes its profile,
  retaining screenshot/accessibility/engine evidence and logs.

## Gotchas

- Scripted behavior proves wiring and UI behavior; live model judgment/production soak remains separate.
- The fixture uses no live provider HTTP clients; its public fallback transport fails closed.
- Questions, answers and results are driven through real cards. Fixture RPC writes are preconditions;
  read-only RPC evidence confirms each user action independently.
- `fixture settle` also checks source pending counts before task terminal state, so a callback
  still awaiting admission cannot be mistaken for finished work.
- A model script is queued before the corresponding event or card answer, so unrelated title/assessment
  calls cannot consume it. Future checks are one day ahead and do not fire during the proof.
- The fixture runs on the shipped default model, `deepseek-flash` (`fixture evidence`'s model
  requests name it).
- Driven 2026-11-07, run `2026-11-06-20-15-59-21696` (scripted: real engine and UI, no live-model
  judgment): the pricing question of options on Needs you, the answer, `Pilot proposal ready` in
  Home's `Updates` (then `Today's output` / `Today`), and completion; the question, Home's `Needs you` (then `Stopping Atlas`) and
  the result card again 2026-11-13, run `2026-11-13-11-08-38-19`; quiet last driven 2026-11-03, run
  `2026-11-03-06-07-21-43335`. The file question it replaced was last driven 2026-10-25, run
  `2026-10-25-15-05-38-63349`.
- `UpdateOpenItems` calls are `read`, `write` (the item's whole block) and `close`; there is no
  `add`, `advance` or `resolve`.
- One option click answers a single-choice question; the answer waits 5 s with `Undo` before it
  goes. Wait for the question's region to go before `fixture settle`.
- The scripted fixtures share [fixture_model.py](../fixture_model.py) since 2026-11-03: the
  Coordinator decides nothing (a report shows as drafted). An app change never reaches it: the
  change starts its Wake-up directly.
- Hourly rounds (`atlas/api/rounds.py`) never run in a fixture: the fixture engines run none,
  and a plain run's rounds fall on the hour between 08:00 and 20:00 unless a kept
  profile's `config.yaml` moves them (The round starts a Wake-up, above). Every round calls the
  model, so a 5-minute schedule costs a call each slot until `down`.
- A round lists a Wake-up it started in the next round's first message, as it stands then
  (seen 2026-11-05: `waiting on the user's answer (answer)`), and again in the first round after it
  ends or changes, with `ended <time>`: both lists select by start or by the task's last change.
  Before that fix (seen 2026-11-05) its ending reached no later round; not driven live since.
- Not driven yet: a card Atlas withdraws and its `Withdrawn by Atlas:` row (no fixture script
  withdraws one); the future check's own line in `OPEN_ITEMS.md` after the answer (read the item's
  `Next check:` from the profile's `home/memories/OPEN_ITEMS.md` before `down`); a round going over
  an app that doesn't tell Atlas of its changes (a CRM: needs a real account); live-model decision quality (see [Live proactivity](./proactivity-live.md)),
  live provider registration/renewal, overnight checks (the computer shows no operating-system notification banner since 2026-10-26);
  these require separately authorized live acceptance.
