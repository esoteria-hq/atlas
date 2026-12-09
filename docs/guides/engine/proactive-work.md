# Proactive work

A Wake-up's stage, observations and their admission, what an event's run reads, investigations and Open items, the Decision model, the Round, cards of Atlas's own work (their moments, notices, liveness, one card per item, joining and withdrawing), source events, and first useful discovery. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

- A Wake-up's stage before its work (`proactive_observations.stage`: pending, waiting, held,
  admitted, cancelled) is written only by `store/observations.py`, which writes with it the five
  columns the release before reads the stage from (`admitted`, `task_id`, `closed_reason`,
  `waiting_reason`/`waiting_since`, `held_owners`); triggers keep the stage in step when that
  release writes them. Readers ask the stage's groups (`unadmitted`, `handled`), never the five.
  A cancel never reaches a Wake-up that started work.

- Every row of the Wake-up inbox ends visibly, read by
  `store/wake_up_ends.py` from the row and the work it started, with no state of its own: new
  (pending), waiting with why and since when (its stage, a held one's paused routine, or its
  task's wait on a limit), asleep with the Decision model's why (cancelled where
  `ambient_decisions` says it didn't wake), held behind the task at work on its Open item or
  thread (`open_item_runs.held_by`), working (running, queued, or waiting on its own helpers or a
  command), done, dropped with why (cancelled otherwise, fenced or stopped) or failed. Done says
  how: asked (its task waits on the user's yes, answer or fix, `waits.need`), did it (the Results
  its work or its helpers produced, as Home's Today's output reads them: `trail_cards`,
  `trail_reviewed`, each entry naming its task), told (its last run's Run outcome is card shown
  or held) or nothing (quiet, or its card refused). `atlas trace why` and `atlas trace proactive`
  show it on each kept change, with the run to `atlas trace show`. For a Next check with a live
  question, `atlas trace proactive` says `waiting: answer` instead of `done, asked`. If the task
  stops at that question, it says `dropped: stopped`, or `dropped: withdrawn` if the dismissal
  records a withdrawal. `atlas trace why` still says `done, asked` for a live question; the linked
  run's historical ending in `atlas trace show` stays `waiting` on `answer`.
- The Cards log (`store.cards_log`) reads what became of everything Atlas brought on its
  own from what is already stored, and keeps nothing: an Atlas card gets a line only when it was
  on screen on its own (a Finding with no draft of its work's, a question card, a stuck card),
  each approval card and Result of its work or of a Comeback gets one, and a Wake-up that ended
  with nothing (`wake_up_ends`: done with nothing, dropped, failed) or a change left asleep gets
  one when the user wrote on that thread themselves within three days (a miss), else a Wake-up's
  is "no card". The fate is decided once (`card_fates.fate`), from `card_outcome`, the card's
  dismissal and why Atlas withdrew it (`execution_cards.MOVED_ON`, `card_expiry.unanswered_kind`),
  Not now while it holds, an answer, and Seen (`card_seen`, the desktop's `card.seen`); "after" is
  a later change on the starting thread from anyone but the user (`observations.replied_since`,
  `by="others"`). What it can't tell, because nothing keeps it: a Not now whose morning came, a
  card past the day's number (it keeps no notice, as a Finding does), a notice held for the
  user's hours, a click on a notice, and a stuck card's past once it is no longer stuck. `atlas
  trace cards [--days N]` prints it with the weekly number (`cards_log_view.render`). `atlas trace
  misses [--days 28] [--out <file>]` (`trace_misses.py`) writes a profile's misses as noise-eval
  cases (`evals/noise/README.md`, Misses into cases).
- The Lessons review (`api.lessons_review`; the `lessons.review` job, weekly) is the
  one reader of the Cards log that changes anything: it edits LESSONS.md
  (`docs/adr/2026-11-19-lessons-are-atlass-own-file-under-the-users-preferences.md`). Code counts
  and the model judges. `store.lesson_rules` names each card line of the last 28 days c1, c2, …
  (the newest week whole, older days while the text stays under 40,000 characters), lapses lines
  unchecked for 35 days, and holds each edit the model answers to the cards it cites (`BARS`: a
  bring-less line on four seen cards from three threads on three days, none acted on or handled
  elsewhere; a keep-bringing line on three acted on from two threads; a how-to-bring line, which
  can quieten a kind just as well, on the bring-less floor, acted-on cards allowed), a line the
  user took out (a Remove, a correction's words before, an Undo of the review's add) back only on
  cards seen after, three adds a run and one change a line; it computes each line's record from the cited cards. Fewer than five seen cards and no
  miss make no call. One batch is written through `memory.lessons.edit`, dropping what the writer
  refuses. What Atlas did reads one learned line a batch from LESSONS.md's log
  (`store.lessons_review.learned`, opening Settings' What Atlas brings you), never an action or
  a card, and a run finding review changes since the job last ended well asks nothing. Forget everything cuts a running review off. `atlas lessons review` makes
  the job due now.
- The same call may answer one Lessons offer
  (`docs/adr/2026-11-19-lessons-become-rules-only-by-the-users-yes-on-an-offer.md`):
  `api.lessons_review_offers` tells the model whether one may be made and what was offered
  before, `store.lesson_offers` counts its cited cards against each offer's bar and words the card,
  and `approvals.lesson_offers` makes the `lessons.offer` card in a session of Atlas's own and
  carries its yes through the user's own writers. What was offered and its answer are read back
  from `approvals` (`store.lesson_offer_cards`); `api.card_endings` ends a waiting one at the end
  of the user's working day. The engine's start makes one more, never the model's: "Bring you
  more?" (`api.lessons_review_offers.eager`, `store.lesson_offers.eager`), once ever, when the
  user never chose a level and a Preference asks only for more (`store.how_much_moved`); its yes
  sets Eager and takes those lines out. It waits behind another offer but is left out of the
  review's week (`store.lesson_offers.held_back`).

## Proactive productivity

Current behaviour: `docs/specs/2026-10-15-atlas-event-workflows.md` and
`docs/specs/2026-10-15-proactive-coverage-and-acceptance.md`; each source family has its own
`*-source-observation.md` spec beside them (Google, Microsoft, business, declared, Device).
Across the engine:

- Every verified distinct observation (`store/observations.py`, saved before the provider is
  acknowledged) is admitted by `proactive/event_dispatch.py`, to the accepted event routine that
  owns it (`store/event_ownership.py`) or as ambient work. Authentication, deduplication and echo
  marking are correctness controls; nothing drops a valid event as irrelevant. An email or Slack
  routine's filters are checked just before admission
  (`api/routine_filters.py`): a match they turn away was never that routine's.

- What a run started by an event reads about it is Atlas's own words, never the user's
  (`proactive/event_messages.py`): a wake-up's first message says what changed (source, account
  with its connection_id, resource, version), when, and gives a first look saying how complete it
  is, stored `from_atlas` so it records no direction; a routine that owns the change gets one line
  naming it in its first message, outside any untrusted payload; a job waiting for the user's
  choice of routine stores only its label. Its standing purpose is the wake surface's text in
  the system prompt, not a message. `events.enqueue` stores the wake-up with `Agent.admit` (task
  pickup runs it) and heads its card with what changed in the user's terms
  (`event_messages.holding_heading`, "ENG-42 changed in Linear: Pilot pricing", from the issue read
  when the change arrived; the table is `store.card_headings.HOLDING`) until the run gives it
  its own, so a run stuck before that still names its change. A card's own heading never only
  holds its place: `PublishResultCard` refuses one `card_headings.holds_a_place` matches, a
  question titles its card from its `heading` or first question (`AskUserQuestion` refuses it when
  neither passes the heading check), a draft or approval made in the work gives the card its
  heading (`tools.card_headings.give_heading`), and an Open item's check is named for its item
  (`event_messages.check_name`), never "Follow unfinished outcome".

- An investigation rereads the actual current source before it reads Open items
  (`store/open_items.py`): a private document, never a card, a page or a Task checklist. Each
  item is its own record with its own version, its revision
  (`docs/adr/2026-11-11-open-items-are-records-read-one-at-a-time.md`): Atlas reads the list as
  one line per open item (`open_items_file.listed`) and one item as its fixed block, its lines
  then its notes (`open_items_file.block_of`); a write carries that item's version and conflicts
  only when that item changed. `open_items_file.parse` checks a block Atlas writes (every line,
  real dates in the user's zone, Whose move, Tracking, a Next check with its reason of at most
  300 characters, a heading of at most 120, notes of at most 2,000) and passes over code's lines
  (Live card, Decisions asked, Already told, the last two from `open_item_notes`, Work so far, and a
  copied block's Closed line); its lines end at the first blank line, and the rest is notes. Work so
  far points to the runs that worked on the item (`store/open_item_work.py`): the newest three, one
  per session, by the root tasks that wrote or opened it, own or carry on a card on it or ran its
  check, each with its session id, kind, start, how it ended (`run_outcomes`' words, a waiting
  draft, still working) and the files and mailbox drafts it left, then how many older are left out;
  never the run reading it (`block_of`'s `reader`), and never a run whose session expired. A run
  opens one with ReadTranscript when it needs the detail (`background_run_text._WORK_SO_FAR`, said
  to a Wake-up and a check that have the tool); nothing of it is put in a run's first message. A
  block's Sources line takes kind · account · id, kind · id for a source Atlas keeps itself (account
  `open_items_file.OWN`; a Rolodex page is its path whatever account it is written with), or an
  email thread's id alone (`open_items_file.source_ref`), and shows each back the same way. A
  block whose move is the user's refuses a Next check after a Deadline still ahead
  (`open_items_file.AFTER_THE_DEADLINE`). A
  write's result says what its block doesn't show (`tools.open_items._told`): notes it left off, sources
  a 31st pushed out, and sources a snippet deleted from the Sources line, which stay until
  `remove_sources` names them. An item keeps 30 sources, its first and the newest after it
  (`open_item_sources.MOST`). An item is found before a second one is made: inside the add's
  transaction, work Atlas started itself adding an item that cites a source an open item already
  cites (the same kind, account and id, the sources its run was started by included) adds nothing,
  and the write is refused with that item's block to write onto, unless it names the item in
  `separate_from` (`open_items.add`, `_sharing`, `tools.second_items.found_first`). People never
  match; a source naming a whole account or Mac (`observations.WHOLE_CONNECTION`), an item the run
  already wrote and a distinct observed promise's conversation never stop an add, and the user's own
  work adds as before. `OPEN_ITEMS.md` and `CLOSED_ITEMS.md` in `memories/` are every
  block, rendered from the table after every store change and after a migration (`db.connect`),
  for the developer; no engine code reads them. Every
  source family adds that reread as one fresh read (`event_messages.add_fresh_read`: read time,
  version, that it replaces the first look, and its coverage).

- The Decision model (TypeSafe's Jev) decides each ambient app change before it is admitted
  (`api/ambient_decision.py`, `docs/adr/2026-11-01-jev-decides-which-ambient-events-wake-atlas.md`):
  `source_observers._admit` runs `ambient_decision.check` after the routine filters, one call per
  change to `integrations/typesafe.py` with the rubric (`YES`, `STOP`, `which_item`; a stop
  holds unless a yes question that lifts it is sure enough, `LIFTED_BY`; `automated` and `scam`
  are asked only of email and chat, `automatic_reply` only of email, `ASKED_OF`) and a state of
  the change
  (`ambient_decision.words`: the email the notice is about, about 2,000 characters, then the two
  sent before it, 500 each, each with its subject (a CI run's email names its pull request there
  alone), unsent drafts left out; a Slack message's words as Slack sent them,
  kept as the change's `preview`; `ambient_decision.marks`: an email's List-Id, Precedence and
  Auto-Submitted headers, whether it has List-Unsubscribe (never its link) and Gmail's
  Promotions), one line per open item (marked when the user asked for it), MEMORY.md's
  Preferences and HEARTBEAT.md's standing checks. Mail no person wrote (the `automated` stop)
  wakes Atlas only when the user asked it to watch that thing, the mail ends an item, or it is
  surely about a buyer or the user's money, and being about an open item doesn't lift its
  "nothing to act on" (a passed check on a PR only Atlas's own item tracks stays asleep), while a
  sure buyer does (`docs/adr/2026-11-11-automated-mail-wakes-atlas-only-when-asked.md`). An
  automatic reply to the user's own mail (`Auto-Submitted: auto-replied`) that says only that its
  sender is away (the `automatic_reply` stop, which counts only on mail with that header,
  `ambient_decision.settled`) is lifted only by a sure problem (a bounce) or "asked to watch",
  never by the thread's buyer or money; one that says the buyer left, names a new owner or sends
  the user's work elsewhere isn't held. The noise eval's gate runs the same `settled`. An item
  the user asked Atlas to watch, open and still monitored (`ambient_decision.watched`), gets all
  its news: a change whose own source it cites (`open_items.citing_change`, the Wake-up's own
  match) wakes Atlas before any call, kept with that item and the model "watched item" and no
  scores; one the model matches to it (`which_item`) wakes Atlas whatever the stops say, its
  scores kept as ever
  (`docs/adr/2026-11-18-what-the-user-asked-atlas-to-watch-always-wakes-it.md`). A change it left
  asleep that the user then handled themselves is a miss in the Cards log, and `atlas trace
  misses` turns it into a case for its eval, `evals/noise/`, which is how the developers tune it
  for every user; nothing tunes it for one. Work Atlas started
  itself opens no Open item on such mail left asleep, unless something on its thread has woken
  Atlas since (`ambient_decision.left_asleep_unwritten`, refused in `api/open_items_control`). A moved Google
  Calendar event's change carries its old start (`previous_start`, from what
  `google_calendar_wakes` last kept of a timed event still to come), so a move doesn't read as
  nothing new. A Google Drive document Atlas read before carries what changed since
  (`since_last_read`, `api/drive_changes.py`: the words taken out and put in, six words around
  each, at most eight edits, against the newest observation of the file whose context is still
  kept, `observations.last_kept`), and the Decision model reads that and who changed it last
  (Drive's `lastModifyingUser`) in place of the whole document, so a typo fixed doesn't read as
  the ask and the price the document already held; a document with no complete text kept reads
  whole, as the first time. A Doc, Sheet or Slides file's change also carries its comments and
  replies new since the newest comment the last kept observation read (`new_comments`,
  `api/drive_comments.py`, Drive's `comments.list` from `comments_read_to`, every page of 100 up
  to ten; its open comments the first time; at most ten of 500 characters), which the Decision
  model reads as who commented on which words, saying what, mentioning or assigning whom; the
  newest comment's time and Drive's `version` join the file's fingerprint, so a comment alone is a
  change. A list Drive refuses (a 4xx) leaves the change as it was; one it fails on or doesn't
  answer has the page of changes read again a minute later, as a failed read of the file does. A
  fresh read of a document carries its open comments, or none when Drive won't list them
  (`google_event_context`, `open_comments`)
  (`docs/adr/2026-11-19-atlas-reads-a-documents-comments-with-its-changes.md`). Thresholds and the
  model are `config.decision_model()` (models.yaml `llm.decision`); `create_app(decider=)` takes
  the test's `tests/fakes/fake_typesafe.py`, else `TYPESAFE_API_KEY` from the key file, none
  meaning every change wakes Atlas. A change left asleep is cancelled with the stop that held it
  in words and its scores as why (`ambient_decision.asleep_because`); every decision is kept 90
  days in `ambient_decisions`, and the picked item reaches the Wake-up as a hint
  (`events._item_hint`), with the verdict that the change ends it when `ends_item` reaches the
  yes threshold, and how to close it (`docs/adr/2026-11-16-the-card-saying-an-item-is-over-closes-it.md`).
  When the user asked for that item, the hint quotes their own words (`store/open_item_asks.py`,
  which Jev reads too) and says a card tells them only what those words ask to hear.

- The hourly round starts the same Wake-up for an Open item it finds needing work now
  (`StartWakeUp`, `api/round_wake_ups.py`, `docs/adr/2026-11-05-the-round-starts-wake-ups.md`):
  its finding is an observation (source `atlas.round`, origin "round", `store/round_wake_ups.py`)
  admitted through `event_dispatch.enqueue`, with the same queue limit, and a first
  message naming the item outright, the round's reason and what it read. Its thread is the item's
  own source reference on the first named source's connection (an email's thread_id), else the
  named source, else the item's first reference. Its card keeps `origin_kind` "event" and the
  item, and goes straight to the user. Refused, saying why: an item closed, paused or stopped,
  already started this round, its work waiting on the user or a limit, work the Decision model
  only guessed is about it (`round_wake_ups.work_on`), proactivity off, a full queue. A start for
  an item or record other work is at work on is admitted and answers that it waits: it starts at
  pickup once that work ends (one run per Open item, below); held, it waits through proactivity
  off, and ends at pickup, saying why, once its item is no longer open and followed. A round's `UpdateOpenItems`
  may not set a Next check to now (only a later time); the next round's first message lists the
  Wake-ups the last one started and how each ended, a dropped one with why.

- An Open item's Next check is its one timer, and a due one starts a Wake-up on the item
  (`proactive/next_check_wakes.py`, `store/next_checks.py`,
  `docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md`): each pass writes one row for every
  open, followed item whose Next check has come (source `atlas.check`, origin "check", version
  `<item>:<check_at>`, so writing it twice writes it once), the longest overdue first and only
  while the checks running or waiting for a place take less than a quarter of
  `execution.active_tasks`; the rest stay due for a later pass, as when the queue is full. One that
  came due while the engine was off starts at the first pass after; no round is needed. Its
  first message names the item, why it is due, its sources and live cards
  (`next_checks.context`) and what to do by whose move it is (`event_messages.check_steps`); its
  card has `origin_kind` 'check' and the item, and goes straight to the user. At every pickup a
  row whose item closed, was paused or stopped, or had its Next check moved since by other work
  is let go, saying why (`next_checks.no_longer_due`); a Next check the row's own run set doesn't
  let it go, so a check that wrote its next one and then waited on a busy model, its helpers or
  the user carries on; while proactivity is off it waits there like any Wake-up. A
  check that fails sets the Next check again after 15 minutes, doubling, at most a day, halving
  toward its goal's end date, with no card the first time; when the failure repeats, its item
  gets one stuck card with Try again, saying what Atlas couldn't check and why, and no other
  while that one stays (`next_checks.failed_again`, key `check:<item>`); Try again sets the Next
  check to now, and the next check that ends takes the card away; one that ends with no later
  Next check leaves the item waiting for news, and one written since its row fired is kept even
  when it came due while the check ran (`next_checks._later`), so its own row starts it; a goal's
  end date passed stops following the item, the user told on a card
  (`next_checks.end_passed`). An item one of the user's chats opened (its check continues a task
  whose session the chat list shows, `REPS_CHAT`) comes back to that chat instead: a Comeback
  (`store/comebacks.py`,
  `docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md`). Each pass asks
  `comebacks.destination` (which chat, `comebacks.opened_in`: a chat's turn reads each open
  item as opened in this chat or another, and a write from another chat that changes what
  the item is about is refused, `tools/chat_items.py`): while that chat's newest turn is
  ready, running or waiting it holds, writing nothing; while proactivity is off it holds too;
  once the chat is quiet the same
  `atlas.check` row is admitted to a hidden turn of Atlas's own there (`chat_wakes.own_turn`), in
  one transaction, outside `next_checks.room`. Its hidden wake names the item
  (`harness/comeback_news.wake`); the run's first Task note carries the facts (the item as a
  check reads it, with the chat's own newest reads for an item that names no sources
  (`comeback_news.READ_HERE`, else `UNSOURCED`), its Deadline once it is within the hour and no
  Comeback of the chat wrote within that hour, how long ago the user last wrote, how often Atlas wrote there on
  its own since, what it last said and when it last came back, the chat's other open items) and
  the request that makes it news, so it owes no reply (`undelivered_reply.for_news`). One that
  sent, reacted and carded nothing and ends on words is told once that nobody saw them
  (`undelivered_reply.UNSENT_COMEBACK`), since they may be its news; only its own send reaches
  the user after that, and one that already sent is never reminded. The check's ends above read the row's task, so they hold for a
  Comeback too, and it holds and waits on `item:<id>` as a check's run does
  (`open_item_runs`); the user's Stop on it stops following the item. A ready Comeback waits
  behind a later turn the user wrote in its chat (`comebacks.behind_the_user`), and the user's
  cut past one still waiting (Ask it again, an edit) lets it go and hands its check back
  (`comebacks.cut_away`). The row is no origin of the turn's cards
  (`review_sources.not_an_origin`), so the next firing never makes a Comeback's draft stale. Its
  end says what it left: `done, told: it said “…”`, `done, told: it left a card in its chat` (or
  both), or `done, nothing` (`wake_up_ends`). An item Atlas, Compose, an ask box, a card's
  discussion or a routine's run opened keeps the Wake-up, and so does one whose chat was deleted:
  a chat deleted while its Comeback runs or waits hands the check back at once (`comebacks.leaving`,
  `comebacks.hand_back`, not a failure), so the next pass starts the Wake-up, and that Comeback's
  row ends `dropped: its chat was deleted`; an engine stopped before the hand-back leaves it to
  the next engine, which hands it back as it starts (`comebacks.hand_back_left`). A Comeback that ended showing nothing (no message and
  no card in play: `comebacks.passed_over`) is no activity in its chat: the chat's mark
  (`chat_turns.marks`), its job (`task.list` latest, `comebacks.latest_shown`) and the chat list's
  last activity and last reply (`chat_list`, so the chat never turns bold for it) read past it;
  the chat list reads past one that has shown nothing
  yet at any status, waiting or at work included, and counts a Comeback's words as the chat's
  last reply only when sent (`_SENT`). A Comeback's reply in `session.history` carries
  what it came back for (`comeback`: the item's id and words, and its next check while the item
  is open, followed and the check is ahead, on its newest Comeback in the chat that shows
  something alone, on whichever page of the history holds it; `comebacks.in_chat`,
  `history.history_comebacks`, which reads the item's Comebacks newest first, each as a page of
  its one turn (`sessions.display_turn`) grouped by that page's own grouping, and stops at the
  first that shows), which the chat shows as a divider, `Watching` and `Next look`; every page
  also names each item's Next look, the reply it shows under and when, whichever page holds it
  (`next_looks`), for the earlier pages a window keeps. A Comeback's run going (`session.resume`'s
  `inflight.comeback`) carries the next check by the same rule, only once its reply shows
  something, so a window that opens the chat mid-run says Next look once. A
  Comeback that showed a message raises one `message`
  notice (`notifications.MESSAGE`) opening its chat, `writes_first` and counted against the day's
  number; a silent one raises none. What a check runs with is kept on its item
  (`store/next_check_authority.py`): whose work it finishes, from the first work to write the
  item, every writer's limits, and the goal's end date, which only comes nearer; so a check of an
  item the user asked Atlas to follow keeps their request's authority (`execution_cards.origin`).
  The check routines of the release before (`open_item_checks`) are switched off; one still in
  flight ends on the same hooks, and the Coordinator still shows a check card it holds.

- The Guest's asks (`proactive/guest_asks.py`, a pass of the engine's own work, `own_work`'s
  `guest_asks`;
  `docs/adr/2026-11-25-a-guests-feedback-reaches-the-developer-through-the-builder.md`): for a
  user the builder marked an invited guest (`store.guest_feedback.week`, never once they paid),
  Atlas asks on day 2 (from one day into the week until day 5 begins) and day 6 (from five days
  in until the week ends), each once, in a chat it starts for the week, "Your free week", named
  as the titler keeps it. Each ask is a hidden turn of Atlas's own there (`chat_wakes.own_turn`),
  its note naming the week's real day, admitted in the transaction that records the ask
  (`guest_feedback.asked`, which says whether it was the first) and only while the chat has no
  turn going. The guest's first reply after each ask is their answer (`guest_feedback.said`),
  which the builder carries to Esoteria; a hidden note never names the chat
  (`session_titles.users_words`).

- Before any card, Atlas answers the last-step questions in `PublishResultCard`'s description
  (already a card for the item, already asked, already told, could it do or guess it itself,
  anything useful at all): a check the run does itself, never a separate model pass. One missing
  connection is one card: a stuck card asking to connect an app the user already has a card for is
  refused (`stuck_cards.asking_to_connect`), so the work finishes without it or ends quietly.

- Every card leaves on its own (`store/card_expiry.py`): a question, a ready-to-approve card (a
  money card too) and a stuck card end at the earliest of the card's own moment, their item's
  deadline and the end of the user's working day (`store/working_day.py`:
  `proactivity.rounds.day_end_hour` in their zone, a card that came after it, or back from Not
  now then, lasting to the next day's end, a whole day with no zone saved). The own moment is
  `useful_until` with `useful_until_why` on PublishResultCard or AskUserQuestion, for a card of
  Atlas's own work only (`tools/useful_until.py`, kept in `store/card_moments.py`, its own table
  so the release before, which reads `execution_cards` with `SELECT *`, is unaffected): one
  later than the end of the day or the deadline is cut back to it, never refused; one already
  past is refused for the run to decide again; it holds for a wait that began before it.
  A result fades off Home at the earlier of its moment and the end of its day and stays in What
  Atlas did; OPEN_ITEMS.md's Live card line names the card by its whole id (the one
  withdraw_card and joining news take, as every tool result names it) and shows the kind, when
  and why then. A card that went
  unanswered stays on its item's Decisions asked (`open_item_notes.went_unanswered`: what it
  asked, its kind, when it was asked and when it ended; never an answer, the item still open),
  which OPEN_ITEMS.md and the round's first message show, so a later card for the item comes only
  with news. Every five minutes, whatever proactivity and the rounds are set to, code takes cards
  past their end time off Home as gone unanswered, their work stopped
  (`api/card_endings.CardEndings` on the task-recovery ticks; no model call; a stuck card's
  thing may raise a fresh card; Bring back on one runs its Open item's check now,
  `next_checks.run_now`, so Atlas asks again on a fresh card if it still needs the user).
  A draft ends with its card at once, however the card went and however its work ended:
  withdrawing a card lets go of every draft of its own work, not only those of the work the
  withdraw stopped (`execution_attention.withdraw`, `execution_cards.holding_drafts`), the work
  stopped first so no draft's end wakes it. The same five-minute pass ends any approval card of
  Atlas's own work still waiting though its work was stopped, which can never go: dismissed as
  Atlas's, "Its work stopped, so this ended with it. Nothing was sent or done."
  (`card_expiry.left_by_stopped_work`; a draft the user brought back is of work that wasn't
  stopped, and a chat's draft, or one made in the user's discussion of a card, keeps a chat's
  rules). So a draft on Needs you is one the user can still usefully send, and the first pass
  after an upgrade ends the ones older releases left (live 2026-11-11: a draft to Phil pending
  342 hours after its card was withdrawn;
  `docs/adr/2026-11-11-a-draft-ends-with-its-card-and-is-never-redone.md`).
  A yes that failed on a card of Atlas's own work is never lost (`store/failed_yeses.py`): once the approval desk publishes
  an approved card of work Atlas started itself (`execution_cards.atlas_initiated`) ended
  `failed`, its open item's Decisions asked keeps the yes as answered, with why it didn't go
  (`open_item_notes.yes_failed`), and the item waits on Atlas, its Next check soon
  (`next_checks.atlas_moves_next`), a time ahead that the end of the run the failure woke
  doesn't clear. A checked send (an email, a meeting change, a Slack message with words), whose
  Try again looks before it sends, is tried once more by Atlas itself 15 minutes later on the
  engine's clock (`api.failed_yes_tries`, on every pass, the try claimed with the card's
  move to `sending` so a restart never tries twice), its outcome said on the item. It isn't
  tried when the item closed, is paused or stopped, news came on a source it cites since the
  failure, or the meeting an invite or a move sets has begun (`failed_yeses.moved_on`): the
  approved words may no longer fit, so the item says Atlas didn't try it and its check makes
  the next move. Any other
  kind, and a card Atlas can't tell went (`unknown`), keeps only the user's Try again. A chat's
  card, a routine's and the user's own work's are left as they were.
  The hourly tidy-up (`api/tidy_up.TidyUp`, beside the rounds; its hour counted from its last
  run's task, so a restart never runs it early), while a card on an Open item is
  on Home and not faded, admits one
  run on its own surface (`harness/background_prompts.tidy_up`, v2's style, no SOUL.md) with the
  sealed `tidy_up` toolset (the sources' reads, `UpdateOpenItems` and `StartWakeUp`;
  `RunAppAction` runs only reads) that may merge, withdraw and close through `UpdateOpenItems`,
  and, for a card out of date, start a Wake-up for its item saying what changed (`StartWakeUp`,
  the round's admission: one start per item per tidy-up, origin "tidy_up", the observation naming
  the card; the card waiting on the user doesn't count as work on the item), never making a card
  itself. That Wake-up's card replaces the old one, withdrawn "Updated: <what changed>" in the
  publishing transaction, its stopped work let go (`store/card_redos.py`,
  `item_cards.let_go_replaced`); only that Wake-up replaces that card, any other second card is
  refused as before. A card the user is working on (discussed with Atlas, a draft they edited, an
  approval on its way; opening leaves no record) isn't replaced: the Wake-up's card is refused
  and its `join_card` puts what changed on that card as a note (`card_redos.note`). A card holding
  a draft that waits for the user's yes is never redone: its `StartWakeUp` is refused
  (`card_redos.draft_waits`), so the same draft never comes back re-dated as new (live
  2026-11-09, a reply to Olivia redrafted every hour with fresh times); the tidy-up withdraws it
  once what it offers has passed, else leaves it to its end time. When its source changed what
  the draft says (a new price, a moved meeting), the tidy-up withdraws it saying what changed and
  starts a Wake-up for its item afresh, whose new card brings the corrected draft; telling that
  from a re-date is the model's judgment (its prompt and the refusal say so). What Atlas did
  shows its result "Started by the hourly tidy-up: <what changed>" (`atlas:tidy_up`).

- The round goes over only connected apps that can't tell Atlas of their changes (not
  `capabilities.TELLS_OF_CHANGES`, nor the Mac), never the user's money apps
  (`capabilities.gone_over`; `config.FINANCE_SWITCHES`: Stripe, Link, Ramp, Brex, QuickBooks, Xero,
  Zoho Books, Mercury, Expensify, Navan), and the
  user's standing checks in HEARTBEAT.md
  (`store/heartbeat_file.py`, OpenClaw's: comments and headings are empty; the `UpdateStandingChecks`
  tool reads, adds and removes one, offered in the user's chat, Compose and the round, never a
  routine's run or a Subagent; only the user's own runs add or remove one, so a round only reads
  them and a message it reads can't change what the user asked Atlas to watch); with neither it is skipped, "nothing for the round to go
  over", and makes no model call (`round_messages.has_anything`); a money app alone is nothing to
  go over.

- No work of the round's reaches a money app, to read, change or buy
  (`docs/adr/2026-11-18-the-round-never-reads-money-apps.md`). The round, and its Subagents, are
  offered no money tool (`toolsets.MONEY_TOOLS` in `ROUND_NEVER_HAS`). The action decision refuses
  a call that reaches one (`tools/unasked_money.py`, in `before_a_call.decide_call`): any tool
  declaring `Account("finance")`, whatever its handler does, and `OpenUrl` on a money app's site
  (`app_sites.app_of`), in the round's work (`store/round_started.by_the_round`). That is work
  with the round's trigger (the round, the tidy-up, the settle and the one-time items cleanup, and
  any Subagent of theirs) and work they started that the user hasn't made theirs, kept as a fact on
  the work (`tasks.round_work`, `open_items.round_work`, `routines.round_work`), because the work
  that started it goes: the round's session 30 days after it ends (`finished_work`), its
  observations after 90. A root task takes the fact as it is admitted (`round_started.admitted`, in
  `events.enqueue`, `scheduler._record_run` and `item_cards.join`) from what started it: a Wake-up
  the round or the tidy-up started is the round's unless its Open item is the user's; a Next
  check's Wake-up is as its item is; a routine's run as its routine is, but a Run now; work
  carrying on a card, and the research on what a card is worth (`round_started.research_admitted`,
  from `financial._evaluate`), as the card's work is. An item takes it from its first writer
  (`next_check_authority.keep`), whoever sets its check later, and a routine from the work that set
  it up (`routine_automation`). The user makes the work theirs: their direction on a task
  (`task_directions.add_authority`: an answer, a correction, a Continue) makes the task theirs and
  the Open item its card belongs to, and so does their Try again on a stuck card
  (`task_methods._try_again`); Try again, Resume or Bring back on an item's check makes the
  item theirs (`next_checks._look_now`, `open_items.taken_by_the_user`); an item their own work
  first wrote is theirs (`check_origin` `task_continuation`), so a Wake-up the round starts on it
  reads too; any save of theirs of a routine, a rename too, clears its fact
  (`round_started.routine_adopted`) and leaves its origin, the task it continues and its Open item
  as they were. A card the user decided runs wherever it was raised. Atlas's own work outside the
  round keeps its money reads: a Wake-up an app's change woke, its Next checks, and a routine
  either set up, which counts as the user's ask and reads money apps on its schedule. A money
  watch stays a
  standing check, answered from news Atlas already gets (an email, a notification); only a regular
  look inside a money app is a routine.

- Notices for cards Atlas brought unasked (`store/notifications._tell`, `unasked`): each settles
  `notifications.SETTLE` (two minutes; tests set 0) before a Device may claim it, and at most
  `bringing.notifications_a_day()` ring a day (the user's `writing_first.notifications_a_day`, else
  their level's default: Quiet 3, Balanced `proactivity.daily_notifications` (10), Eager 20), counted from midnight on the user's clock (the engine's until their time
  zone is saved);
  later ones arrive quietly, unless `PublishResultCard`'s `urgent` gave a specific reason
  (`card_urgency`). A card of Atlas's own work may also be brought quietly on purpose:
  `PublishResultCard` and `AskUserQuestion` take `quiet`, Atlas's reason (a lesson says the user
  rarely acts on this kind, or the user set Atlas to Quiet), only where `Run.atlas_own`
  (`tools.card_arrival`); it lands on Needs you with no notice and counts nothing against the
  number (`notifications.may_ring`), and naming both is refused. Every other card tool
  (`tool_effects.makes_cards`: DraftExternalMessage, a Linear comment, a CRM or calendar change
  held on its card) takes `quiet` beside its heading in work the user's own words didn't start
  (`added_fields`), refused where `Run.atlas_own` doesn't hold; dispatch keeps it on the Atlas card
  the work belongs to once a card the call made waits for the user, and says so in the call's
  result, so the run's words rest on what happened (`card_arrival.keep_for_call`). Live, before
  this, a draft could only ring: under a lesson to bring podcast invitations quietly, 7 of 12
  drafts rang, one of them while its run said it came quietly. Quiet needs a reason the design
  gives: a line in LESSONS.md's Bring less or quietly that hasn't lapsed (`lessons.live`) or the
  user's Quiet level, else it is refused (`card_arrival.NO_REASON`; live, with no lesson a
  Wake-up brought a podcast invitation quietly against the user's Preference asking for them).
  Whatever lesson or level the run cites, quiet is refused for work no lesson may apply to: the
  Decision model was sure the change that started it is a buyer's, about money or one the user
  asked to watch, or its Open item has a deadline or the user's own work opened it, the facts
  the Lessons review reads (`lesson_bounds.of_work`, `card_arrival.NEVER_QUIET`). Code doesn't
  check that the lesson cited is about this kind of card: lines are free sentences, so only the
  model can match one. It never hides a card the floor keeps:
  a tool whose every card the floor keeps for what it declares (a share, a delete, a list put
  into a campaign) isn't offered it, and while a card the floor keeps (a purchase, credits, a
  launch, a send to many: `floor.keeps_its_card`) waits anywhere in the work, a Subagent's in
  its parent's or root's chat included (`execution_cards.waiting_cards`), the work's quiet
  reason is dropped and none is kept, whichever card tool said quiet (`card_arrival.keep`). Its reason is a `card_quiet` row, an urgent one's a `card_urgency` row, a card
  in at most one (`notifications._arrives`), so the release before, which reads every
  `card_urgency` row as urgent, never rings a quiet card: `notifications.quiet_reason` and
  `urgent_reason` read them. Either is Atlas's word for the card as it was when it said it: when
  news joins the card and its work carries on (`item_cards.join`, both ways), both rows go
  (`notifications.decide_again`), so what that work brings rings under the day's number unless
  its run says `quiet` or `urgent` again. A note put on a card the user is working on changes
  nothing. Live, a card quiet for a lesson the user then took back drafted the next invitation's
  reply with no notice. Not `execution_cards.keep_quiet`, which keeps the joining run's own card
  out of view. Outside the user's `writing_first.hours` no Device claims, urgent or not,
  until the hours open, any notice Atlas raised without the user in the turn (`writes_first`:
  every card whose run needing the user has a root whose `execution_cards.origin` isn't
  `user_request`, so the user's ask in a card's discussion is exempt, and as it isn't Atlas's own
  it neither settles nor counts against the number; a routine's and an Open
  item check's among them, a card posted by itself in a chat, `notifications.card_posted`, and
  every notice of a Comeback's turn, its `message` and its cards');
  rounds and their checks still run. Every card that needs the user carries `urgency` (now / today / whenever,
  `store/card_urgency.py`) from its item's deadline.
  At the settle's end, `api.notification_settle` compares up to 16 pending cards with Home and
  closed items through the sealed tidy-up tools, holding their notices until it finishes;
  withdrawing duplicates cancels their notices. One card needs no comparison. Its task binding
  survives restart; a failed comparison, or one still running after five minutes, retries once
  before delivery continues. A queue full for five minutes releases the notices too.

- Once a profile, the tidy-up's first pass with open items admits the look over the items carried
  into OPEN_ITEMS.md (`store/open_items_cleanup.py`, on the round's surface): it keeps what passes
  the opening rule and closes the rest; once it ends, one result card lists what it closed, and
  a reply on that card brings any back.

- Still true? A card that waited (its notice settling, a delivery time, Not now) is withdrawn
  instead of shown when the user wrote on the thread that woke it after it was made
  (`execution_cards.withdraw_if_moved_on`, from `notifications.claim`, `deliver_due` and
  `execution_attention.wake`; `observations.replied_since`).

- One run per Open item at a time (`store/open_item_runs.py`,
  `docs/adr/2026-11-15-one-run-per-open-item.md`): every reason Atlas starts its own work is a row
  of the Wake-up inbox (`proactive_observations`), admitted at once, and task pickup
  (`task_recovery._held`) holds a root task of Atlas's own work while another task is at work on
  its card's Open item or on the thread of the change that started it (an email's thread id, else
  its resource: a Slack thread, a PR; `observations.thread_of`). At work is running, or waiting on
  its helpers or a command; work waiting on the user, or only queued, holds nothing, so ready
  tasks never hold each other. This holds however the task got ready: a new Wake-up, a Round's
  start, the user's answer resuming waiting work, news carried on to a card. The user's chat,
  Compose and a discussion of a card are never held. A saved routine's run (a brief's too) is held
  for what it acts on, a thread it replies in or an item it writes or cites, and never for what it
  only reads (`open_item_runs._HOLDS`). An app's change on the thread, or on a source of the Open
  item, of a Wake-up still waiting to start joins that Wake-up instead of starting its own
  (`observations.waiting_wake_up`, `events.enqueue`); the Task note of the shared run names each
  (`arrived_with`), and an item it opens cites them all (`open_item_sources.observed`). A change
  whose source an open item already cites (`open_item_sources.of_change`,
  `open_items.citing_change`: the match `_sharing` makes, whole-account sources and people never
  matching) is that item's from admission, its Wake-up's card written with it
  (`events._citing_item`); otherwise its thread keys it until its run claims an item. An Outlook email (`graph.mail`) is matched by its message,
  not its conversation.

- Ambient model text stays private; communication goes through `PublishResultCard` or `AskUserQuestion`
  on the owning execution card.

- Whether an Atlas card is live is answered in one place (`store/card_liveness.py`): its stored
  standing (not shown, shown, set aside, dismissed) is one SQL expression with named groups that
  every reader of `visible`, `declined` and `until_at` uses (`STANDING`, `where`), and a Finding's
  fade off Home is one rule (`faded`, which reads the card's own moment itself). Dismissed is
  `execution_attention.declined`; the card's `card_dismissals` row (when, heading, Atlas's reason)
  is read only while it holds (`card_dismissals.find`). The `financial_followed` view spells the
  `kept` group out itself.

- An Open item has one card (`docs/adr/2026-11-01-an-open-item-has-one-card.md`): inside the
  publishing transaction `execution_cards.item_card` finds the card the item already has (shown,
  set aside or waiting to show, not dismissed, and not faded unless set aside, since a card set
  aside starts its day again when it comes back), and `PublishResultCard` refuses a second
  one; a question on Atlas's own card names its item (`AskUserQuestion`'s `open_item`) and is
  refused the same way. Where the word goes instead is one answer (`store/one_card.where`,
  `docs/adr/2026-11-15-one-answer-for-an-items-card.md`) that every refusal of a result, a
  question or a `join_card` names: this work's own card when the item has no other, when the
  tidy-up's redo replaces it, or when this work's own card already waits on the user; else the
  item's card, joined, when it is in front of the user and its work doesn't wait on their
  decision; this work's own card, once that card is withdrawn, when it does; else the item
  itself, with no card. A
  closed item takes no more news (`one_card.join_refusal` refuses a `join_card` on one), so the
  card telling how it ended is the closing work's own, and a card already on an item that closed
  as news reached its work may still publish a result on it, never reopening it (`proactive_result._item_refusal`). A
  card saying its item is over closes it as it is published (`PublishResultCard`'s
  `closes_item`, `proactive_result._close_first`, before the publish, which ends the run), and
  the note joined news brings says to close the item the same way.
  `tests/store/test_one_card.py` holds it over every state of the item's card. Publishing writes the item's Already told line and
  asking its Decisions asked line (`store/open_item_notes.py`), which OPEN_ITEMS.md shows.

- Every card of Atlas's own work belongs to one Open item (`execution_cards.open_item_id`,
  nullable, migration `202610191237_cards_belong_to_open_items.sql`): a Wake-up's, a connection
  assessment's and first discovery's card takes the first open item its work adds or writes
  (`execution_cards.claim`, from `api/open_items_control`; a later write to another item leaves it,
  so a card waiting on a draft is its item's before any result), its result or question may name
  another, an Open item check's card is its item's from admission, and the card for an
  item past its deadline takes that item
  (`docs/adr/2026-11-14-an-open-item-owns-its-works-card-from-the-first-write.md`). An item closed
  as "merged into <id>" of an open item hands its outstanding cards, and the closing work's own, to
  that item (`open_item_cards.leave_with`).
  One item may carry several live cards (`execution_cards.live_cards`). Briefs, write-ups, saved
  routines' runs and the user's own work name none.

- An item's live cards come first (`api/item_cards.py`, migration
  `202610191623_atlas_withdraws_cards.sql`). Every `UpdateOpenItems` read shows each item's live cards
  (`store/open_item_cards.py`: id, heading, what it asks, where it stands) and a check's first
  message and the Round's list its item's, each at its own clock, so a Finding that faded off Home
  is never told as in front of the user (`execution_cards.live_cards`, `card_liveness.faded`;
  the copy of OPEN_ITEMS.md on disk is as stored, since a fade writes nothing:
  `open_items_file.stored`, `execution_cards.shown_cards`; a write carries its item's version and
  passes over the Live card line, so a Finding that fades between Atlas's read and its write never
  refuses the write). News about what a
  live card already asks joins it
  (`PublishResultCard`'s `join_card`): work that ended carries on in a follow-up of the card in
  the card's own session, its first message Atlas's own (`from_atlas`) and its origin the card's
  (`execution_cards.carries_on_card`), unless the work queue is full (`execution.queued_tasks`),
  when the refusal says to record the news on the item instead, never a second card; work still
  waiting on something but the user's decision (a stuck card's fix) gets the news as Atlas's
  message in its session and reads it when it carries on. News never waits behind the user's
  decision (`docs/adr/2026-11-16-news-never-waits-behind-the-users-decision.md`): a card whose
  draft, held action or question waits on the user (`execution_cards.waits_on_rep`) takes no news
  (`one_card.Withdraw`), and the refusal says to withdraw it saying what changed and publish this
  work's own card with what holds now, or to record the news on the item when it changes nothing
  the card asks; one the user is working on (`card_redos.worked_on`) gets the news as a note on
  it (`one_card.takes_a_note`, `card_redos.note`). Work still
  at work (a task of it running or queued, a helper's too) carries on in a follow-up the same way,
  its opening hidden so it moves after the turn going on (`task_openings`), held at pickup until
  that work ends; withdrawing a card while its work runs is refused. The joining run's own card stays quiet (`execution_cards.keep_quiet`). A card
  whose ask is done or no longer applies is withdrawn (`UpdateOpenItems` `withdraw_card`, with a
  reason): every unfinished task of its work stops (`tasks.stop`, its routines kept), and a stuck
  card's own though its work already ended, its stuck state cleared, its pending reviews
  withdrawn as Atlas's, so nothing carries on as if the user had dismissed it; the card is
  dismissed with `card_dismissals.withdrawn_reason`, which `execution.get` and `trail.dismissed`
  carry, and Bring back returns it with its words. The stops and the dismissal land together
  (`execution_attention.withdraw`): a card that can't be withdrawn stops nothing, and why is the
  tool's error. Only a live card of the
  named item's, of Atlas's own work and not the run's own, is joined or withdrawn; an item closed as
  merged names the item it was merged into. A draft still waiting for the user that Atlas's own
  earlier work proposed is withdrawn the same way by its approval id, named with the item its card
  belongs to: dismissed as Atlas's with the reason, as a replaced reply is (`api/one_reply.py`),
  unless the user changed it or has it open; a refusal says it still waits. When that draft (or
  held action) is all a live card's work waits on, naming it names the card, which is withdrawn
  with its work stopped first, so the work never wakes to redraft (`item_cards._waiting_only_on`).

- Work Atlas started itself (`execution_cards.atlas_initiated`: an event, a connection, a
  follow-up, or a check Atlas scheduled from its own work; a check finishing a task the user asked
  for keeps that task's authority, `execution_cards.origin`) never executes a Stacked send or
  sales action. Its other changes follow the permission level: on Auto-review one Auto Review
  checks as its card runs runs once allowed, the reviewer told Atlas started the work
  (`action_decision.edits.waits`, `ProposedAction.started_by_atlas`,
  `docs/adr/2026-11-01-atlas-own-actions-go-through-auto-review.md`); any other waits on its exact
  card. Browser and computer steps follow the ordinary scope check, so reading needs no card.

- Capability (`proactive/capabilities.py`) is not health (`source.list`): connected never means
  monitoring. `proactivity_settings()` reads the `proactivity:` keys (see Config, `docs/guides/engine/config.md`).

Private Open items retain bounded source_refs (source, connection identity and resource, with
optional version, URL and quote). Exact source search returns candidate outcomes, resolved ones
included, never merge permission. A goal is unique among open items only, so a resolved goal can
recur. Each revision keeps dated evidence and a source snapshot; get pages at most 50 history
entries. Replay checks retain source versions from every archived stage and occurrence; display
page limits do not let older evidence reopen a resolved goal. Archived resolutions cannot silently
change. advance edits the same outcome and its
Next check atomically. Resolving stops only active executions, preserving completed quiet
checks, and settles the promise the item tracked (`promise_observations.settle`: its leaving
its Rolodex page then starts no new investigation). A failed check
re-arms with backoff, quiet until its failure repeats, then one stuck card on the item until a
check ends, and the user's Stop on a check pauses its
item (`store/next_checks.py`).
Every item's Next check runs however the item was made, first discovery's included; an item with
no Next check stays followed, waiting for news, and the user's Resume looks at it again now, past
an end date its goal had too. The user's Stop on the work that began an item, or whose request its
check finishes, stops following it (`next_checks.stopped_with`). The day's last round closes the
day. The round itself hands work due now to a Wake-up, never to the item's Next check. An event whose only owners are paused routines is held
(`held_owners`) outside the pending window until one of them changes. See
docs/adr/2026-10-14-open-item-source-identities.md.
Shared-source pause matching distinguishes disjoint observed promise identities (`atlas.commitment`
resources, `<page path>#<what>`);
a distinct promise can retain its own check while the paused outcome remains untouched. Matching
goals/promises and ambiguous generic conversation evidence still cannot resume or duplicate it.

Protected source-event callbacks follow `docs/specs/2026-10-15-atlas-event-workflows.md`.
Google/Graph/custom routes are exact registered POST-only gateway exceptions, forwarding raw
bytes and verification metadata to a fixed profile. Provider signature/token/schema/replay and
current scope verification remain inside that profile; admin routing contains no provider secrets.
Native provider observers and selected Device/research checks feed the same direct Atlas path,
with current context before private outcome maintenance and optional card communication.

## First useful discovery

First-time mail onboarding admits one durable initial experience (`store.first_discovery`), excluded for existing connected profiles. `api.first_discovery` pages a fixed 30-day window independently of the Rolodex's readings and submits bounded four-thread batches through the existing observation/task runtime. `connection.discovery` is a private batch source, not a real connection-ready event; batches cannot invalidate each other's prepared reviews. The main model chooses useful unanswered requests, own promises or stalled buying conversations from current evidence.

The `first_discovery` toolset and surface ask no questions, hand off no sign-in, record no screen and create no routines/helpers (`toolsets.never_asks()`: every tool that may wait on the user, as its declaration says); an Open item they keep still gets its check. `PublishFirstDiscovery` rechecks actual mail, literal quotes, own/other direction, due timing, exclusions, full-thread fingerprints and the profile-wide ceiling of three successful normal cards. Source-grant fences remain live. Findings and coverage survive reconnects; a provider account's coverage and retained source identity move to its new connection row rather than creating a second experience. Replacement stops unfinished old tasks and preserves still-pending obligations in published conversations. Failure/retry is private progress, not a first-value blocker card. A batch whose run waits on the user's decision (a card's approval, a question's answer) is settled: its looking is done, and the next batch goes on meanwhile; a run held by a limit (the model held, a budget) keeps its batch unsettled and the rest waiting (`api.first_discovery._waits_on_the_user`, `docs/adr/2026-11-11-first-discovery-keeps-what-a-batch-found.md`). A settled batch's conversations are checked wherever its finding came from, so the next batch is conversations nobody was given yet; a conversation a finding came from is given again only after the rest of the month, for a second obligation in it (`store.first_discovery.settle`, `pending`). Ordinary requested follow-up is unchanged.

Home reads separate discovery coverage through typed contracts; published/seen timestamps are distinct and viewport visibility never follows from listing a card. The objective is useful value within 30 minutes, never a claim proved by fixture tests. See `docs/specs/2026-10-18-first-useful-discovery.md`.
