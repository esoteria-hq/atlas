# Sessions, messages and events

A chat's session on the socket: the turn state, live and stored sessions, message files, `prompt.submit` and what runs once, corrections, `on_screen`, Stop, history, step words, widget questions, SendToUser and the Status line, the event vocabulary, event numbers and replay. Moved from `atlas/api/AGENTS.md`.

- A chat's turn state (`turn.state`, `contracts/turns.py`) is a snapshot sent the way a profile
  event is, but only to the clients following that chat
  (`docs/adr/2026-11-10-the-engine-sends-each-chats-turn-state.md`): idle with how the turn
  ended, working, stopping, held, or waiting on the user (an answer, a card, a check of whether an
  action went, a sign-in, Hand back), its task's id, `built_at` and `fresh_for`. `turn_states.py`
  builds it from the run going in the `LiveSession`, the user's Stop, the chat's newest top-level
  task (its status and wait as `store/waits.py` means them) and the held actions' cards waiting in
  the turn (`chat_approvals.waiting_in_chat`); nothing of it is stored. Each live chat's
  `TurnTeller` sends it when it changes (a run starting, its `message.complete`, its end, a card
  raised or decided, a Mac permission wait, `session.interrupt` and `task.stop`), again every 30
  seconds while the turn is at work and someone follows the chat, and afresh after each
  `session.resume` and `session.events.since` answer. A client's `Outbox` keeps it outside the
  events' bound, one per chat, a newer one taking the place of one not yet written.

- Live per-session state lives in one place, `live_sessions.py`: the event sequence, the replay
  buffer, the running run (with its snapshot: the user's message and the reply so far) and the
  attached clients. A session has one id, live and stored. Every attached client receives every
  event of the session, through its own outbox (`event_buffers.py`); a client further behind than it holds
  (256 events or 4 MiB) is disconnected with 1013 and catches up by replay. Each run event
  becomes the wire payload it is sent as in `run_payloads.py`.

- A chat started from an area page says so: `session.create {area, starter}` (one of the five
  work areas, `atlas.work_areas.WorkArea`, and the start's skill id). The live session holds them
  until the chat's first message stores it, and `prompt.submit` writes them into the new
  `sessions` row in that same transaction (`store.chat_areas.started_from`): before then the chat is
  the live session alone, so nothing can be lost that the chat keeps. Each is kept the first time
  it is given and never changed (`chat_lifecycles.WORK_AREAS` moves only from unset), so a
  `session.create` sent again under its key with another area changes nothing. What the chat
  holds reads the area through its session, a Subagent's through its chat's
  (`store.chat_areas.areas`), and every listing of it sends `area`, null for none: `task.list`'s
  tasks, approval and execution cards, `artifact.list`, `document.list`, `campaign.list`,
  `session.list` and the Trail's cards, files and drafts.

- Work not started from an area page finds its area in the engine (`store.work_area_rules`), by
  the first rule that answers: a routine's run takes its routine's area (`RoutineView.area`: the
  suggestion's it was added from, the chat's it was made in, or the task's Atlas made it to
  finish) as the run starts; a run takes the
  area of a starter skill it loads (`work_area_starters.json`, the starter table, less
  `writing-routines`, which only sets a routine up); a card places its chat by the business
  category of the app it acts in (`work_areas.CATEGORY_AREAS`; a campaign's work is Sales, a
  money app's change or purchase Finance) or, in mail, calendar or chat, by the Rolodex
  relationship of the first person it reaches (a client or prospect: Sales, a vendor:
  Operations). Each places the chat the work is for, a Subagent's its chat's, through the same
  set-once move (`chat_areas.place`), so the first rule to answer keeps it. The Trail's routine
  runs, Atlas's own results and briefs read the area of their task's session, and what Auto
  Review let go (a routine saved) its call's.

- A card in a chat the user started from an area page (`session.create` with `area`) keeps
  that area, whatever its own rules say: a vendor email drafted from Finance stays on Finance.
  The chat records who chose its area with the area itself (`sessions.area_from`: `user` from
  `session.create`, `atlas` from `chat_areas.place`); a chat placed before that record reads as
  Atlas's. Any other card keeps the area its own rules (the app's category, the person it
  reaches) give it when it is made (`approvals.area`, set once by
  `chat_lifecycles.CARD_WORK_AREAS`), whatever its chat's: one chat Atlas placed can hold a
  prospect's email (Sales) and a Brex memo (Finance). Only a card they give no area, and every
  card made before the column, reads its chat's. `approval.list`,
  an execution card's `reviews`, the Trail's decided cards and `financial.summary {area}` all
  read the card's own area first; tasks, chats and the execution card itself keep the chat's.

- An area page's starts are the engine's (`can_handlers.py`, `contracts/can.py`): `can.list
  {area}` answers the area's rows of `work_area_starters.json`, each with `added_at` (midnight UTC
  of the row's own day, so a start new to Atlas is new to every user; the first 50 are dated
  2026-11-13, the day the desktop's table they came from was last checked), `last_used_at` (when
  the newest chat whose `sessions.starter` is that start began, `chat_areas.starters_last_used`;
  null for none) and `pinned`, the pinned first in the order pinned. `can.pin` and `can.unpin
  {area, id}` keep the pins as config.yaml's one `work_areas:` line (`work_area_pins`), four an
  area at most: a fifth, or a start the area doesn't offer, is refused (invalid params) and
  nothing changes. Each answers the area's starts as they now read. `session.list` sends each
  chat's `starter` too, so the desktop finds what a start made last time. The desktop keeps its
  own copy of the table (`app/work/area-starters.ts`) only until `can.list` answers.

- Stored sessions travel on the same socket, read through `atlas.store.sessions`: `session.list`
  (chat sessions only, most recently active first, each with a preview of its first message) and
  `session.history` (what the user sees: compacted messages in and flagged `compacted`, replaced
  ones and compression's summary out; each reply with the user's `rating`; with `turns`, a page:
  the newest that many user messages before `before` and what follows them, and `older`, the
  `before` of the page ahead; without, the whole session, as older desktops ask). `reply.rate` rates the
  reply to one of the user's messages up, down or not at all (null): the rating rides that reply's
  first assistant row's display metadata, and nothing feeds it to the model or memory.
  A message Atlas sent as a voice memo carries `voice_memo` (`message.sent`, `session.history`);
  `voice_memo.segments {session_id, tool_call_id}` answers its stretches (the first at
  most 280 characters, then 1,500, five at most, `truncated` past them) and `voice_memo.audio`
  one stretch's MP3, base64, spoken by Deepgram's Aura-2 the first time it is asked for, costed
  then (settled in `call_allowances`, and recorded as a `speech` side call by
  `store.paid_calls`, which `atlas trace list --jobs`, `atlas cost` and the spend alarm read; a
  side call has no session and outlives the chat, so it records the stretch's length and voice
  (`719 characters as aura-2-thalia-en`), never its words; a refusal leaves a WARNING line with
  Deepgram's status and `err_msg`) and kept in
  `voice_memo_audio` (`voice_memos.py`,
  `docs/adr/2026-11-04-atlas-speaks-voice-memos-with-deepgram-aura-2.md`).
  `session.resume` attaches a client to a stored chat or Compose session and registers it in the live
  registry (a ready task reads as a run going, except one Forget everything holds back, which
  `task.list` gives a `held_line` instead); `prompt.submit` reaches live sessions only, so after a restart a client resumes
  first. `session.rename` gives a stored chat session the user's own title; `session.search` finds
  the chats the chat list shows by the user's words (best match first, each with a snippet;
  never a page ask or a brief's session, `store.sessions.REPS_CHAT`); `session.delete`
  stops its task family, revokes cloud work, settles its paid Sales quotes as Stop does
  (`sales_quotes.settle_chat`; their lookups, Atlas mailbox orders and mailboxes are the Atlas
  balance's and stay), removes its messages, and drops it from the live registry so a later
  submit is not found. Compose, job and event sessions are never listed,
  found, read, renamed, deleted or submitted to from chat (4004), live or not. Compose has
  read-only resume/replay for its own client; jobs/events cannot use chat resume.

- Message files (`message_files.py`, `store/message_files.py`): `message_file.start` (an open
  chat session, any file but an empty one, its kind known by its ending first, then its media type,
  from the store's `KINDS`, each with its word and its most: 25 MB a picture, 200 MB audio, 500 MB
  video, 250 MB any other, a kind Atlas doesn't know included; the renderer's `extras-words.ts`
  takes them by the same table, generated as `MESSAGE_FILES`), `message_file.write` (base64
  chunks of at most 1 MiB, each written at the offset already received so a retry after a crash
  keeps it once; `message_file.received` says
  that offset, so a send a dropped connection cut off carries on) and `message_file.finish` (kept only when the size and SHA-256 match, hashed off the event loop) put a file in
  `message_files/`
  (`docs/adr/2026-10-11-message-files-travel-in-chunks-on-the-socket.md`). One no message carries a day after it started goes on the engine's next look for jobs, unless it waits as the
  answer to a task's question (`store.message_files.drop_abandoned`). `prompt.submit`'s
  `file_ids` (at most 20, the session's own, a correction's too) name them: the model is told
  each one's name, kind, size and `file_id` in the message's `api_content`, and of a file Atlas
  doesn't read itself, to open it with `CopyToCloudComputer` or, with no cloud computer, that
  Atlas keeps it but can't open it (`tools.message_files.cant_read`), pictures go to the
  model with that message's run (`Agent.run`'s `pictures`), each as the model takes it
  (`atlas.pictures.prepared`: an iPhone's HEIC, a TIFF or a BMP as a JPEG, any at most 2048 px
  on its long side; one Atlas can't open refuses the message, -32602), and the files are attached
  to the stored user message, which `session.history` lists them on (`files`). An edit names them
  again to keep them; `session.delete` deletes them, with the transcripts kept of audio ones.
  `create_app(transcriber=)` hears a recording the user sent when `ReadMessageFile` first reads
  it (when not given, `voice.chosen_speech.ChosenFiles`: the speech model
  `voice.speech_model` names when the file is heard, `voice.local_meeting_stt.ParakeetFiles` on
  this computer by default, Deepgram or another cloud company with the user's key when chosen,
  and without its key a failure telling the user to add it in Settings › Speech; tests pass a fake, `tests/api/test_ws_audio_message_files.py`, or put a stand-in
  runtime on disk, `tests/api/test_ws_files_heard_here.py`); its one listening line
  (`listened.log_listened`) names it `Parakeet file <message file id>` or `Deepgram file
  <message file id>`, never its name or contents, with the true reason it closed (how many
  windows it was heard in, the model not ready, no sound, unreadable, an HTTP status, the error,
  or `cancelled`); it is never a meeting's Recording and shows on no meeting page. `message_file.remove` unbinds a
  file from a card's waiting question before it is answered (`task_inputs.unbind`); refused once
  the question is no longer waiting. The side pane reads one back only in the session it was sent
  in (with a message, or with the answer to its task's question; `message_files.sent_in`): its
  bytes a chunk at a time (`message_file.read`, `store.message_files.read`, never the whole of a
  long recording, so the side pane plays it), and for what the desktop can't draw from bytes its
  words, read as data (`message_file.text`), or a workbook's sheets cut to the grid
  (`message_file.sheets`), in `artifact.text`'s and `artifact.sheets`' shapes (`file_reads.py`,
  which the published file reads share), or a picture Chromium can't draw (an iPhone's HEIC or
  HEIF, a TIFF) as the copy the model takes (`message_file.picture`, `FilePictureResult`: base64
  and its media type, from `pictures.for_model` off the event loop; a file that isn't a picture,
  or one Atlas can't open, is refused, -32602; the user's file stays as sent, so Download reads it
  with `message_file.read`; `MessageFileReadParams` is `MessageFileParams` with an `offset`). A
  card file (an email's attachment, a Slack message's or a text's file) reads the same through
  `approval.card_file_text`, `approval.card_file_sheets` and `approval.card_file_picture`
  (`CardFileParams`), fetched as `approval.card_file` fetches it (`CardReads.attached`: file
  sources, digest-checked, kept a minute, refusing a place that now holds another `name`).

- `prompt.submit` answers with the user's message's stored id (`message_id`, as `session.history`
  lists it). Edit and regenerate are the same call with `truncate_before_message_id` (a user
  message from `session.history`) and `confirm_truncate: true`: that message and everything
  after it leave the conversation, and earlier messages keep their ids. Refused while a run is
  going (4009) and for anything but an active user message of the session (-32602); a compacted
  one is refused with a message saying it was compacted.

- A message runs once (`sent_once.py`): the desktop sends each under an id of its own
  (`client_message_id`), stored with the message's id and how it landed (`store/sent_messages.py`,
  written in the transaction that stores the message; a correction's as the run stores it). The
  same id sent again, after a dropped connection or a restart, runs nothing and gets the first
  answer; a repeat sent while the first is still being taken in waits for it
  (`LiveSessions.landing`). `prompt.status {session_id, client_message_id}` says whether it
  landed (`received`, with its `message_id`), answered once it has or never will: a correction
  still waiting for the run is waited for, even after its submit's socket closed. A session the
  engine never stored has received nothing.

- A plain `prompt.submit` while a run is going is a correction (`LiveSession.correct`, the run's
  `RunControl.correct`), never refused as busy: the answer waits until the run has stored it
  and says how it got there, `{status: "steered", message_id}` (it waited for the step going, a
  model call, a compression or a tool; `redirected`, a call cut short for it, is only in
  answers from before 2026-11-04), then
  `message.correction {message_id, text}` goes to every attached client and the reply goes on;
  one run, one `message.complete`. Refused with 4009 and a reason when the run is stopping, the
  user stops it before it took the message, or it ended first. Its files go with it as a new
  message's do (named to the model at the run's next step, pictures shown with it, attached as
  the run stores it; `session_corrections.correct`), and messages sent while the run works reach
  it in the order their submits came, one with pictures held its turn while they are prepared
  (`LiveSession.arrival_order`), so every message sent is answered, in order.

- `prompt.submit`, `page.ask` and `meeting.ask` take `on_screen {page, card?: {id, kind,
  summary}}` (`contracts/compose.py` `OnScreen`; the page at most 200 characters, the kind 60,
  the summary 300, refused past them) when the user said the words over Atlas's own window: the
  page's name as the window shows it and its lit card. The model reads it before the words as
  data, never instructions (`api/on_screen.py` `as_heard`, as a Compose press reads its screen:
  "On Atlas's screen when the user spoke: the page …; the lit card …", "this" most likely the
  lit card unless the words point elsewhere, then "The user said: …"). A lit approval card's
  draft is read from the card by its id, as it waits with the user's edits in it, and fenced in a
  `<lit_card_draft>` block (`card_wakes.carried`: To, Cc, any Bcc, subject, its own words whole,
  its files by name), so "what does this email want?" is answered from the body; a
  card that is no approval card (a routine Atlas proposed) is its summary alone; a
  correction carries it the same way (`RunControl.correct(text, told)`). The stored message, its
  `message.correction`, `session.history`, a page's kept asks, the title and the task's authority
  keep the words alone. Typed messages never send it (`tests/api/test_ws_on_screen.py`).
  An edit target sent with a message is checked with sessions.check_editable_message before
  withdrawing work, so an invalid edit cannot queue dismissal/release callbacks that outlive a
  database rollback. Page/meeting asks validate before resuming waiting work. Ordinary
  corrections preserve waiting drafts; explicit Stop and replacement withdraw them. No words
  confirm a routine: routines save with no yes
  (docs/adr/2026-10-29-routines-save-without-a-yes.md).

- `session.interrupt` stops the session's run (`LiveSession.interrupt()`, through the run's
  `RunControl`): it answers `{status: "interrupted"}`, then the run's last events follow (steps
  the stop kept from running, as failed, and `message.complete` with status `interrupted` and
  what Atlas had written). With no live run it still stops queued or waiting durable tasks and their descendants.
  It also ends every coding job the chat launched that hasn't ended, on the cloud computer or the
  user's Mac, even one allowed on its card under a turn that already completed, and tells no run
  of it (`coding_job_cards.stop_the_chats`):
  each is cancelled through its own driver before the answer (`coding_job_stops.send`), and one
  that can't be reached yet is tried again on each upkeep pass. `task.stop` sends its jobs' Stops
  on the cloud computer the same way, and a Mac's on the next upkeep pass.
  Its chat's clients hear the turn state before the answer: stopping when a run took the Stop,
  else afresh, wherever the turn now stands.
  A terminal task with no such job answers `not_running`; an unknown id is 4004. Any client may stop
  a run, not only the one that started it.

- `session.history` groups what is stored the way the user saw it live (`history.py`): an entry
  per user message (`role: "rep"`) and one per reply (`role: "atlas"`), whose `parts` are its
  words and tool steps in order, with each correction (`{kind: "correction", message_id,
text}`, from a user row marked `out_of_band`, never its sent copy) where the run took it in
  (`text` is its answer, the last words Atlas wrote; `interrupted` when the user stopped it, from
  its last assistant row's display metadata, not when a correction followed that row). A step's
  `ok` and `summary` were stored with its result (null: no result stored); its `at` is when that
  result was saved, else when it was called (Unix seconds). `history.tool_step`
  and `finish_tool_step` build the steps of both the stored history and the live snapshot
  (`session.resume`'s `inflight`). A successful `ShowInfoCards` step carries the info cards
  it showed (`contracts/info_cards.py`: `HeadlineCard`, `ProductCard`, `ShipmentCard`),
  read back from its stored arguments by `history.info_cards`. A quiet chat
  publishes `info_cards.shown` and includes an `info_cards` reply part in history and the live
  snapshot, so clients show the cards without the tool step. A message that listed info card
  ids does the same, keyed by its SendToUser call: its cards are read from
  `store.info_card_ids` (`history_messages`' `shown_cards`, `history.message_cards`), and the
  message carries `cards_at`, where its cards' lines start in its `content`
  (`docs/adr/2026-11-07-info-cards-show-by-id.md`). A quiet chat likewise publishes
  `screen.requested` for a successful `RequestTakeOver` and includes a `screen_request` reply
  part in history and the snapshot. A streaming chat reads both from its steps.
  An approval card follows the step that proposed it; a Subagent's card that waits in the chat
  (its Auto Review card, a computerUse Subagent's website send) follows the chat's Task call that
  started it (`card_lists.session_cards`, `delegating_calls.started_in`), and its
  `approval.request` goes out on the chat's session, not the Subagent's
  (`LiveSession._publish_cards`), so a helper's approval cards reach the user in the chat that
  started it.
  Discovered calls are shown using their concrete operation and arguments in both live events
  and reloaded history; model history retains the original bridge call and its call id.

- Every step reaches the app in plain words, never only its tool's name: `doing` while it runs
  ("Checking your calendar") and `did` once it ran ("Checked your calendar"), from
  `atlas.tools.step_words` with who or what from its arguments where cheap, on `tool.start`, each
  history and `inflight` step, and `task.list`'s recorded `steps`; a recorded step of a campaign
  Atlas runs from Atlas mailboxes (`store.stackless_campaigns.atlas_run` of its call) in Atlas's
  words ("Made a campaign from your Atlas mailboxes"), never its supplier's name.

- Widget questions retain each option's description and style in `option_details`, keyed by
  label, alongside the existing labels and values. The desktop renders every option's details.

- A chat's run talks only through SendToUser
  (`docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md`): `Run.speaks`, and
  `LiveSession` sends its clients `message.sent {tool_call_id, type, content, images, attachment,
  cards_at}` (then `info_cards.shown` for the cards a message listed)
  (each message whole; `tool_call_id` null for words the run ended on unsent, which the engine
  sent for it), its cards and its `message.complete` (whose `text` is its last message), never its
  `message.delta`, `message.retract`, `reasoning.thought` or `tool.*` (a `tool.waiting` for a Mac
  permission excepted: it is a card). In their place, the Status line:
  `status_line.set {text, on_cloud_computer}` (third person, "is checking your calendar", written
  automatically by `StatusLineDirector` for the request and active work, including background
  helpers, or else the phrase for a kind of step; `on_cloud_computer` true while a step on the cloud
  computer runs, Atlas's own screen step or a hand-off to a computerUse helper
  (`declarations.on_the_cloud_computer`), whatever the words, sent again with the same words when
  only it changes) and `status_line.cleared` (sent just before `message.complete` when a turn ends
  with no active background helpers, or when stopped); `inflight.status_line`,
  `inflight.on_cloud_computer`, `SessionResumeResult.status_line`, and `TaskView.status_line` carry
  what they say now. A reaction is
  `message.reaction {message_id, emoji}` (null emoji: taken off), kept as the user message's
  `reaction` in `session.history`. Its stored words are
  `DisplayMetadata.private`, so
  `session.history` (`history.history_messages`) and `inflight` show a `message` part per send
  that worked (and per `sent` ending), no text or steps, and the ids of its other calls in
  `call_ids`, where a Connect card or Secure Form sits. Compose and runs without SendToUser keep
  the vocabulary below.

- Event vocabulary: `message.delta`, `message.retract {text}` (the reply's last words, the end
  of those since its last step, are taken back: the model call that wrote them was given up, asked
  again at once after its output limit or tried later; `inflight` drops them too), `tool.start {tool_call_id, name, arguments, doing, did, at}`,
  `tool.waiting {tool_call_id, wait}` (the step waits on a busy provider before trying it again:
  `wait` is `{provider, reason, seconds}`, the provider as the user knows it, why in their words,
  about how long; null once the step waits on none, always before its `tool.complete`, Stop
  included; live only, never in `session.history`, and `session.resume`'s `inflight.waiting` is
  the one going), `reasoning.thought {text, at}` (what Atlas is thinking about before its next
  step, in the user's words: the heading of a reasoning summary part OpenAI streamed, worded by
  `step_words.thought_line`, none when it names a tool; asked for by models.yaml
  `llm.reasoning_summary`; live only, never in `session.history`; the next `tool.start`,
  `message.delta` or the run's end moves past it), `tool.complete {tool_call_id, name, ok,
  summary, at, info_cards}` (a step's
  `at`: when, Unix seconds on the run's clock; `info_cards`, the cards a `ShowInfoCards` step
  that worked showed, as its history step has them), `message.complete` (how the run ended,
  `complete`, `error`, `interrupted` or quiet `yielded`; yields carry empty text, other outcomes
  carry the last model call's text, as far as it got; the run's
  tokens and cost summed over every finished call), `message.correction {message_id, text}`
  (the run took in a correction; also a part of `session.resume`'s `inflight`),
  `approval.request`,
  `session.title {title}`, `status.update {kind, text, compacted_through}` (`compacting` as
  compression starts mid-run, `compacted` with the newest message it compacted when it is done),
  `computer.update {state, text, page_title, page_url, route, held_by, lifecycle}` (what the user's cloud computer is
  doing for the session: `starting` while the machine broker wakes it, `waiting_for_turn` while
  another session holds its browser, `ready` on the page named, `out_of_hours` or `unavailable`
  with the broker's reason as its text; `route` is how its browser reaches sites now, `mac` while
  a Mac's tunnel is attached, else `cloud`; `held_by` is who holds the mouse and keyboard of the
  update's task (else the task the session is on), `atlas` or `user`, in every update, kept per task
  as the cloud computer keeps it: a Take over or Hand back says it (from any device, so every
  window hears it), a page Atlas is using says `atlas`, opening the Screen and a refusal that keeps
  the task on the Screen ask the cloud computer (`/screen/control`; the Screen's ticket doesn't
  wait for the answer, which follows as an update), a demonstration starting and a recording that
  pauses give the task to the user on the cloud computer itself and their answers say so
  (`control`, read in `cloud_computer_recordings.py`), a deleted task is Atlas's again, and any
  other update carries what the cloud computer last said for that task, `atlas` before it said;
  every session on the task hears a new holder, and no session on another task does;
  `lifecycle` is the cloud computer's stage as the machine broker last said it, one declared set
  (`atlas/computer_lifecycle.py`: sleeping, starting, recovering, updating, ready, out_of_hours,
  unavailable), `ready` once the cloud computer answered work; worded in
  `computer_updates.py`, published from the cloud computer client's listener, which `create_app`
  registers; when the route or the holder changes, each session the client told hears its last
  update again, without its page or task, and when the stage changes each hears it, as its state
  too unless it is ready (`cloud_computer_updates.SessionUpdates`)),
  `transcript.partial`, `transcript.final`.
  Each event carries a sequence number, counted per session within the session's `epoch`. The
  numbering outlives the engine process (`store/event_numbers.py`): numbers are reserved ahead
  in blocks in the database, the next block once half of one is used. A database another process
  holds past the wait never makes a publish raise: events go out on numbers reserved already, then
  wait in order until a reservation succeeds (`live_sessions.RESERVE_AGAIN_AFTER`), so no number
  goes out unreserved. Closing a session (an idle drop, or the engine shutting down)
  writes its last number (held past the wait, it keeps the reservation), so after a deploy a session numbers on from there in the same epoch
  and a client that saw every event replays from its number without reloading. After an engine
  that stopped without closing, the session numbers on past its reservation, so a client holding
  a number may have missed events and is told to reload; `session.delete` forgets the numbering.
  `session.title` goes to every client whenever a session's title changes, attached to it or
  not, so a chat list hears a name that lands after the user moved on: the
  harness's titles reach `LiveSessions.publish(session_id, payload)` through
  `Agent(on_title=)`, and a rename publishes on the loop's next turn, so its answer goes first.
  Every event published goes into the session's replay buffer (its latest 512 events, at most
  4 MiB). Past 64 live sessions or 64 MiB of buffers in all, idle sessions (no run, no client)
  are dropped least recently used first; one dropped is opened again like a stored session and
  numbers on from its last seq. `create_app(event_buffers=...)` makes every bound small in
  tests. A reconnecting client sends `session.events.since {session_id, epoch, last_seen}` and
  gets exactly the events after `last_seen`, attached again in the same step so live events
  follow them; `truncated` says the buffer no longer reaches back, the engine stopped without
  closing the session, or the epoch is not the session's, and
  the client reloads with `session.resume` (whose `inflight`, the reply so far with its tool
  steps among its `parts` and the step waiting on a busy provider now, if one is, and `epoch`
  and `latest_seq` say where the events go on) and
  `session.history`.
