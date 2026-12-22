# The Session page (chat)

The chat: the Session page, the engine client and the chat socket, the chat store, corrections, Stop, messages, steps, the session list, a chat's question and compaction. Moved from `desktop/AGENTS.md`.

- Chat's behaviour is the chat feature's (`store/`, `api/`); its look is old Atlas's Session page
  (`app/session/`, below). The main window owns the chat stores (`ChatContext`), so leaving the
  page keeps the session, and Home's ask box starts one.

An empty new chat invites the user in (`new-chat-invite.tsx`): at most two things "From your
day" and four to "Or try", each press putting its words in the box unsent. Both are the day's
starters (`starters.today`, `api/starters.ts`), read on each visit, again every few seconds
while the engine says `preparing`, and once more when it says `again_in` (starters owed whose
call waits out an interval) if that falls within three minutes of the visit (`againAfter`); while none is written, the next meeting that has not started (`nextToCome`; one under way is never "your next meeting"), the first stop and
the "Or try" chips (`dayInvites`, `OR_TRY`), with the two fixed lines ("Who has gone quiet this
month?") only when none will come (the model off, nothing written and nothing owed), never while
Atlas writes or owes them or before the first read; once written with none from the day, the
meeting and the stop alone (`chatStarters`). Only Atlas's starters are reported, shown once a visit and a
press as a pick, under place `starters` (`usePlaceReports`); Home's door line and an empty Needs
you report theirs picked by click or by voice (`useDayPhrase`).

`app/session/`, old Atlas's Session page: the session's title (no heading to see until the chat
is named, as in Claude, then the name fades in; the window title and crumbs say "New chat") and
"Atlas · You asked" over a rule, with the Cloud computer entry beside the title once the chat used
it (The Screen), its messages in one 760px column (`SessionMessages.tsx`), and the
composer at its foot: the last message ends 56px above it, and what scrolls under
the column's foot fades over 32px instead of meeting the box. Message words (an answer's markdown,
the user's bubble) show the text cursor, though the window's chrome keeps the arrow. Send is a bare
arrow until words are in the box, then solid ink. A session opens from the rail, ⌘K, Home's ask box or ⌘K's "Ask Atlas"
(`startSession`); there is no new-session button, as in old Atlas. The page is on the session its
navigation names (`id`), and a new session names itself once the engine gives it an id. A
background ask (`askInBackground`: the Rolodex's and a person's check-ins and Do it, a promise's Ask Atlas to do it) starts a session of its own
straight through the engine (`session.create`, `prompt.submit`) and only refreshes the rail: the
chat store, and so the chat the user has open, never changes.

Old Atlas's chat pieces the engine takes on one by one show only where `chatExtras()` says this
Atlas backs them (`api/chat-extras.ts`): message files (`ComposerFiles.tsx` takes any file by +,
paste or drop within `extras-words.ts`' limits, its kinds the engine's `store/message_files.py`
`KINDS`, generated into `contract/generated.ts` as `MESSAGE_FILES`, known by ending, then media
type, each with its most: 25 MB a picture, 200 MB audio, 500 MB video, 250 MB anything else, up
to 20 a message; a send a dropped connection cuts off carries on from `message_file.received`
(and `previewOf` draws code by
that table's Code endings); the + key's hint and the drop area say both in the same words,
`WHAT_ATLAS_TAKES`; the chat store's `sendFiles` (`store/chat-files.ts`) sends them in
chunks of 1 MiB, the engine's most, before the words, a refusal keeping them on the box, and
answers the session they went to: the words follow only while the box still shows that session
(a chat opened meanwhile gets neither); Home's ask box takes them the same way (the + key, a
paste, a drop anywhere on Home), keeps them with its words in `Unsent` under `home`, and its Start
(`startSessionWithFiles`) hands them to the new session ahead of the words, Home staying put, its
Start held, until they went; a
picture the app draws (`drawsPicture`: PNG, JPEG, GIF, WebP, BMP) shows as itself there and in
the chat, a HEIC, HEIF or TIFF as a file, though the model sees it (as the engine's JPEG);
`RepMessageView.tsx` shows them, opens every picture (a HEIC, HEIF or TIFF chip too) large in the
picture viewer (see `docs/guides/desktop/file-cards.md`), and opens beside the chat each other file the pane can show
(`api/engine-reads.ts` `shownOf`): from its bytes those `previewOf` in `api/mac-file-sources.ts`
draws (a PDF, a recording as a player (`MediaPreview.tsx`'s `<audio>` on the file's
own bytes; a `.webm` plays in the video player), and text, data and code as written), and from
the engine's reads of it (`engineReadOf`) a Word or PowerPoint file or a notebook as a document
page of its words (`message_file.text`), an email file's words as lines, a workbook as its
sheet grid (`message_file.sheets`), its words when the engine can't read its sheets, and a
HEIC, HEIF or TIFF as the picture the engine draws of it (`message_file.picture`: the OpenFile's
`preparedPicture`, which `MediaPreview.tsx` reads through the sources' optional `filePicture`
in place of `fileBytes`; Download still saves the user's own bytes); an edit sends them again) and session marks on the rail (`session.marks`
through `api/chat-engine.ts`, every 3 s). The files an answer made are its file cards (`docs/guides/desktop/file-cards.md`).
Each finished answer's keys (they wait while the chat's turn is Atlas at work, between its
runs too, and show once it is over or waits on the user, or the reply failed or was stopped:
the turn state, below; `useChatJob` in `use-tasks.ts` reads the job once for the plan and the
cards) are Copy,
Good answer and Bad answer (`reply.rate` through
`store/chat-rating.ts`: shown at once, taken back if the engine refuses; pressing the pressed one
takes the rating off) and Ask it again; beside a reply's messages they show while the user points
at or tabs into one: Copy for that message's words, and on the last message the
thumbs and Ask it again (`AnswerKeys` with `beside`; a reply from before SendToUser keeps them
under it). Their room is kept beside Atlas's message from its first word, so the box doesn't
change width when the reply ends. The user's own message has Edit, Copy and Send again. Old
Atlas's pins, progress panel and cost quote are gone.

- `src/shared/engine-client.ts` (`EngineClient`) speaks the engine's `/ws` JSON-RPC, typed by the
  generated contract; `src/shared/` builds into both main and the renderer and imports neither
  Node nor Electron. The renderer owns the chat socket; main only hands it the server and token
  (`window.atlas.connection()`, client.json read fresh on every connect), and the token rides
  the `atlas-bearer.<token>` subprotocol. (The user's time zone travels on the device line, not
  here.) Profile events
  (no session, never replayed, such as `rolodex.changed`) reach `onProfileEvent`. Its connection's
  lifecycle is declared once (`shared/chat-socket.ts`: not started, asking for the address, not
  set up, dialling, open, waiting to dial again, stopped; the moves between them; what each says
  to `onState`, `connecting` before `start()` and `closed` after `close()`), and one `move`
  changes it. It pings
  every 15 s (the engine's answer is the heartbeat; the engine sends none of its own), drops a
  socket the engine has said nothing on for 60 s, a ping unanswered (the stall watchdog),
  and dials again on the rule every line to Atlas keeps (`shared/redial.ts`):
  1 s doubling to 60 s after a failure, exactly (no jitter), 0.5
  to 3 s at random after the engine closed an open socket (1000, 1001, 1012), and within 250 ms
  once Atlas
  looks reachable again (`reachable()`: the window's `online` event, a signed-in answer to the
  reach check, and main's one state saying Compose's socket reached Atlas; for Compose's, main's
  `device/online.ts`, its own checks, and the window's socket opening). The moments a socket may have died without a close
  start a check (`checkNow`): the computer waking or its screen unlocked (main's `main/wake.ts`
  sends `atlas:wake`, heard as `window.atlas.power.onWake`, absent at the website; main's Compose
  connection is checked too), the network back (`online`), and the window shown or focused
  (`api/wake-checks.ts`). A check pings the open socket and replaces it if nothing at all arrives
  within 3 s (a busy socket's answer may wait behind a large reply), dialling again at once with
  its failures forgotten; one that sends anything is kept, one check runs at a time, and a dial
  waiting its turn goes at once with its failures kept, so its waits go on growing. It follows every
  session it creates or resumes (an epoch and the last `seq` seen); after a reconnect it asks
  for each one's missed events (`session.events.since`) and dispatches them once, in order, and
  when the engine can't replay a session exactly it tells `onStale` listeners to reload it.
  A request that changes something goes through `engine.once(method, params)`, never
  `engine.request`, whose types refuse it naming the fix: `once` sends it under the request key
  of the user's intent (`src/shared/request-keys.ts`, kept in `localStorage`), so a second press
  while it goes, a Try again after a lost answer, a reload or another tab goes under the same
  key and the engine answers as it first did; once connected again the Client asks
  `request.status` for each lost key instead of sending it again, lets go of one refused or
  never received, and has every page read again (`onLanded`, in `MainWindow`) for one done or
  unknown, keeping its key for its hold. Pressed again then, one done before a restart answers
  `ALREADY_DONE` (a success: a caller that needs the answer takes it with `answerOf`, which
  rejects saying Atlas already did it), and one cut off rejects with `UNSURE` ("Atlas stopped
  before it could say whether this went through…", which a Settings page shows through
  `notSaved`); neither runs again, and every page reads again.
  Each connection first asks whether the engine takes keys (`request.status`; an engine from
  before them has no such method) and sends none if not, so the desktop and the engine may be
  released in either order; a probe that fails any other way leaves it unknown, and the next
  request asks again. An intent made of several requests is one `engine.command`, its steps sent
  `under` its key (a request that makes something new each call goes `fresh`, a key of its own:
  a new chat for a first message): a background ask (`askInBackground`) opens its chat and sends its message
  under one key, so pressing Ask for the intro twice opens one chat
  (`docs/adr/2026-11-09-one-request-key-per-user-intent.md`).
  Profile events (no session, never replayed: `rolodex.changed`) reach `onProfileEvent`
  listeners; the main window's `readPeopleAgainOnChange` (`api/people.ts`) invalidates every
  Rolodex read (`PEOPLE_KEY`: the people, the pages, an open page, its History) on each
  `rolodex.changed`, so an open Rolodex or page reads again after Atlas writes or changes a page
  (a reading, a Fix) or the user undoes a change. The engine sends it to a socket once that socket
  has read the Rolodex (`rolodex.pages` or `rolodex.page`).
  `followPages` (`api/followed-pages.ts`) hears `pages.changed`: each page it names is followed
  until the connection drops, and its reads, held ones too, are read again once.
  `readPagesAgainOnChange` (`api/page-changes.ts`) does the same for `routines.changed` (the
  routines) and `connections.changed` (Connectors, the calendar's months and the mailbox, held
  reads too, so a page opened later never first shows the state from before the change): a
  routine's resumed run, or a calendar connected in the browser, shows without a reload. Each
  card's `approval.update` and `financial.changed` read the money again the same way (Home's In
  play, `FINANCIAL_KEY`, and the month's tally, `TALLY_KEY`), so a figure said or undone on any
  page shows on Home at once (live 2026-11-07 In play kept the old Grow total until the user left
  Home and came back). `financial.changed` skips reads of a page the engine follows on this
  connection (`unfollowed`), since the engine names that page itself when its money changes. Each of these reads, and Needs you's card list on
  `financial.changed`, runs one at a time (`api/read-again.ts`): events while a read runs read once
  more after it lands, never cancel it or start another; a page named again while its read runs
  waits for it (live 2026-11-11: 33-52 `financial.changed` in 15-30 s each started a 2 s card-list
  read). The
  recorder's reports read the meetings again only when a report differs from the last.

- `store/chat.ts` (`createChat(engine, { onActivity })`): the open session's transcript, whether
  a run is going, sending, opening a stored session (`session.resume`, then `session.history`
  for its newest `NEWEST_TURNS` (20) user messages and the replies after them, a fifth of what it
  read before; `showOlder()` puts the `OLDER_TURNS` (100) before them ahead (read once however
  often it is asked while it comes), and a chat read again during a visit (Atlas speaks, it goes stale, another computer's
  run) keeps everything it showed before the new page's first message, matched by stored id: the
  turns typed this visit and the pages brought in; the first read after opening takes the newest
  page whole. A card still waiting further up (`app/session/waiting-cards.ts`, `readEarlierFor`)
  gets one earlier page read in for it per visit, once the chat is open and Atlas isn't working
  (twenty turns plus one page of 100 reach further than the old 100-turn first read); a card not
  found that way is remembered as a miss for that chat for the window's life. Earlier pages come from `ChatState.older`, and the transcript's "Show earlier
  messages" asks for it, keeping the user's place; a chat the user left lately, of the last 20,
  shows as they left it while it loads, so going back never blanks to "Opening the session") and
  starting a fresh one (nothing reaches the engine until its first message). A dropped
  connection leaves a reply streaming: the replay finishes it. The open session is reloaded
  (`session.resume`'s snapshot of the run going, then `session.history`) only when it goes
  stale (the engine restarted or no longer has what was missed), when a load failed for want of
  a connection, or when a run this window isn't showing starts (another computer's). It listens
  to the engine only while observed. A load that failed for want of a connection (a chat opened
  while Atlas was out of reach, the one already open included: the page opens it on every
  `navigate` to it, `nav.opened`, or a reload after a drop too long to replay that was cut off)
  sets `refreshWhenBack`: the chat says "This chat may be out of date. It will refresh when Atlas
  is back." until the connection opens and it loads. It is the chat's one line: the
  job's "Atlas couldn't read how this is going. Reconnecting will try again."
  (`ChatTaskProgress.tsx`) shows only for a read that failed while the chat is connected.
  A reply is its `parts` in the order they happened: text, and tool steps (`tool.start` adds
  one running, `tool.complete` marks it done or failed with its summary); `message.complete`
  carries the last model call's text, which stands for the words streamed since the last step.
  One job is one reply: the run going carries on Atlas's latest stored reply when nothing of the
  user's was stored after it (a run the user's message started follows that message), its next
  run after a yield, a wait or a check-in included, even before it has stored a step; what both
  hold shows once. Old turns remain separate even if they reused a tool call ID.
  A stored reply comes from `session.history`, and a run going from `session.resume`'s
  `inflight`, with its parts already grouped. The Reply module (`store/reply.ts`) owns a reply's
  parts from all three sources: a stored or snapshot part as a part (`storedPart`), each part's
  identity (`partKey`: a step, a sent message, a Take over request and info cards by their call,
  an approval card by its id, a correction by its stored id; words have none, and no id on the
  wire), what each run event does to the streaming reply (`withRunEvent`), its ending
  (`endedParts`), the join of a job's stored and live halves (`joinedReply`: from the first stored
  part whose key the live reply holds; when none is shared, the longest run of words that ends
  one and begins the other shows once) and what sits under it (`underReply`: the calls it holds,
  its info cards, the Mac permission it waits on). Every run event goes through `showsRun()`
  (an asked card's only while it still asks), and
  `message.posted` (Atlas said something by itself, a routine's finding, with no run) through
  `readAgain()`, so the open chat reads its history again to show it.
  `chat.ts` holds the public `Chat` and composes siblings split by topic: `chat-transcript.ts`
  (the state's types, the atom and every change to it), `chat-run-events.ts` (which run events
  reach the streaming reply and which change the transcript), `chat-history.ts`
  (`session.history` into messages, `inflight` into the streaming reply),
  `chat-session.ts` (the open session: follow, open, start new, reload when stale) and
  `chat-send.ts` (send, correct, edit, regenerate, stop; a first message goes to the chat made
  for it even when the user opened another chat while it was being made, and the window stays
  where they went; a message that fails in a chat the user has left says so in a toast, with its
  words). Both stores change their atom through
  `store/updater.ts` and word a failed request with the api's `reason(error)`.

- Corrections: while a run is going the composer stays usable, files included (the + key, a
  paste and a drop work as when idle; the files go to Atlas first and ride the correction's
  `file_ids`), and what the user sends
  (`chat.send`: once they type, the stop key is Send again) is a correction to that run: a
  `correction` part, with its files, is added to the streaming reply at once (shown by `ReplyView.tsx` as the
  user's ink bubble inside the reply), and
  `prompt.submit` gives it its `messageId`, or a line saying why Atlas couldn't take it. This
  request has no generic thirty-second response timer: the engine may still be finishing a tool.
  An unacknowledged correction visibly waits for acceptance. Socket loss leaves acceptance
  uncertain; only an explicit engine error says it was refused. Replayed acceptance clears that
  uncertainty, and a known stored id wins over a late transport failure. Heartbeat/socket failure
  still ends the request, and reconnect never resubmits it. A correction Atlas will never read
  (refused: the run stopped, ended or is restarting first; or it never reached Atlas) stays in
  the reply with why, and its words go back into its chat's box only when the box is empty
  (`chat`'s `onUnread` → `Unsent.recover`, which `Composer` follows), so a
  refused send's draft comes back without overwriting the current one
  (docs/adr/2026-11-07-a-message-sent-to-a-stuck-model-call-cuts-it-short.md). A correction the
  engine hasn't stored, waiting or refused, also survives the run's snapshot when the chat is
  opened again or reconnects (`reply.withSnapshot`): the snapshot holds only what was stored.

- Every message, correction, edit and background ask goes under an id of its own
  (`store/sent-once.ts`, `submitOnce`: `prompt.submit`'s `client_message_id`). When the
  connection fails before the answer, the desktop asks once connected again whether it landed
  (`prompt.status`, asked again on each new connection until the engine says): landed, the
  message has its stored id and the reply goes on from the replay; not landed, it says "This
  message didn't reach Atlas. Send it again." (an edit's conversation goes back as it was); when
  the engine fails to say, "Atlas couldn't say whether it received this message." (a correction's
  problem stays `uncertain`). It is never shown as refused, and never sent twice.
  `message.correction` marks the user's own part taken (the answer may land after the event) or
  adds one sent from another computer; `session.history` and `inflight` carry them as parts.
  After a correction the reply's step line says "Reading your ask." until Atlas writes again.
  `message.retract` takes the words it names off the end of the reply's last words (a model call
  given up and asked again), so the words written again never follow them; Compose ignores it,
  as it does the words.

- The turn state: a chat's composer, Stop key, Status line and replies read one thing, the chat's
  turn (`store/turns.ts`, `chat.$turns`, `turnOf`), as the engine says it (`turn.state`: idle
  with how it ended, working, stopping, held, or waiting on the user for an answer, a card, a
  check, a sign-in or Hand back; `docs/adr/2026-11-10-the-engine-sends-each-chats-turn-state.md`),
  with this window's ask over it until the engine says again (a message sent is working, a Stop
  stopping). A turn at work the engine says nothing more of within its `fresh_for` drops back to
  idle. A chat the engine never told of (an engine from before turn
  states) is read as before (`fallbackTurn`): a reply streaming or `useChatJob`'s `working` is at
  work, its `held` held, its reconciliation wait waiting on a check. The chat store keeps no
  `running` flag: a reply streaming is the run going, which a message corrects.

- Stop: while the chat's turn has a Stop (`turns.stopKey`: Atlas at work, the turn held, or a
  cloud effect awaiting reconciliation) and the box is empty, the composer's send key is old
  Atlas's solid stop square ("Stopping" once pressed, until the engine says the turn moved on),
  and Escape stops too before the window hears it as Back, whichever computer started the run;
  with words or files in the box Escape does nothing, so a message half made never stops the job.
  `chat.stop()` sends `session.interrupt`, which stops the run and the whole job. A stop the engine
  refuses or never answers gives the turn back as it stood, the key Stop again, with a toast
  saying Atlas couldn't stop the work. A run's stop sends
  `session.interrupt` and the reply ends when `message.complete` (status `interrupted`) arrives,
  keeping its parts as streamed (steps the stop kept from running may follow its words, so the
  complete's text is not re-applied). A stopped reply ends "Stopped." (or "Stopped before it
  answered." with no words), live and from `session.history`'s `interrupted`.
  The same Stop and Escape remain available while a cloud effect waits for reconciliation (the
  turn waiting on a check). Stop sends no outcome receipt and never resolves or retries the
  uncertain step.

- A chat shows Atlas's messages (`message.sent`, `session.history`'s `message` parts) each in a
  grey box of its own on the left (`ReplyView.tsx`'s `SentMessageView`, `paper-3`; back-to-back
  ones 4px apart, inline code on a white chip): its Markdown words in the box, and under the box,
  never in it, the images and a file it sent as file cards (`FileCards`, a Mac file's card for a
  Mac path), as an answer's own file cards stand; a message that is only a file has no box; a voice memo (`voice_memo`) shows as its memo (`VoiceMemoBubble.tsx`: Play speaks
  it stretch by stretch from `voice_memo.segments` and `voice_memo.audio`, the next fetched while
  one plays, a seek bar, its words with the one being spoken marked, a pressed word played from,
  and a line when the memo was too long to play whole). It never shows Tool steps, thoughts, a step count or timer, or the plan checklist
  (`docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md`): while Atlas works the
  Status line stands under the reply with moving dots, and the page's orb moves (`StatusLine.tsx`, `Reply.statusLine` from
  `status_line.*` and `inflight.status_line`): "is checking your calendar" shows as "Checking
  your calendar…", the dots alone while Atlas thinks, each line held at least 800 ms
  (`HeldLine`, shared with the capsule), a
  compaction note over it, unchanged by a follow-up the user sends, gone when the turn ends;
  Atlas's reaction (`message.reaction`, `RepMessage.reaction`) is a pill under the user's bubble
  (`RepMessageView.tsx`); and a
  Mac permission it waits on (`Reply.waiting`) is its card. The asked cards
  (Saved-login row, Connect card, MCP App card, Secure Form, Secret request card, in that
  order, `app/cards/AskedCards.tsx`) sit under the reply whose calls (`underReply`: its steps' and
  `Reply.callIds`, from `call_ids` and the cards' own events while they still ask) asked. One table
  (`api/asked-cards.ts`, `ASKED_CARDS`) says for each how a chat's cards are read, which event
  keeps them live and when one still asks; one hook (`useAskedCards`) reads, upserts by id and
  reads again on reconnect and on a stale session, for all five; each card's file only draws and
  answers.
  A reply of messages ends as it stands: `message.complete`'s text is its last message again.
  What follows describes replies from before, and the step line Approvals' cards still use.

- Tool steps (`StepLine.tsx`, worded by `steps.ts`): old Atlas's step line, one per run of
  steps between the reply's words, the group "Atlas's steps". It says the step going (moving
  dots, plum words) or the last one done (an ink check); with several, a key opens every step,
  saying the steps done and how long since the first began, "3 steps done · 2 min" while working
  and "5 steps · 4 min" after (never "N of M": a job's total isn't known ahead, and "22 of 23"
  kept growing), the time from the steps' own `at` once it passes 5 seconds. A step reads as the engine's words for it (`doing`
  while it runs, never the tool's name), then its summary once done, else its `did`, or
  "Failed: …". A task's "Recorded task
  steps" and a meeting's task progress use the same words. While
  Atlas reads before it acts or writes, the line says "Reading your ask.", and after a step
  "Working out the next step."; what it is thinking about takes their place once
  `reasoning.thought` says, until it acts, writes or ends. While it thinks the line also says for
  how long once that passes 5 seconds ("· 2 min", counted from when the run last wrote, took a step
  or took in the user's words, on this computer's clock: `Reply.changedAt`). It shows no separate
  last-completed summary beneath the activity line; tool details stay in the expandable steps. While a running step
  waits on a busy provider (`tool.waiting`, or `inflight.waiting` on a reload) it also says so
  after what it does, in steady plum (`describeWait`: "Waiting on Slack: it limits how often
  Atlas may read (about a minute)", the length said roughly), until `tool.waiting` with no wait,
  its `tool.complete` or the reply's end.

- Edit and regenerate (`chat.edit(id, text)`, `chat.regenerate()`): a user message carries the
  engine's `messageId` (from `session.history`, or from `prompt.submit`'s answer), and the store
  resubmits with `truncate_before_message_id` and `confirm_truncate`, cutting the transcript
  there at once. An edit the engine refuses puts the transcript back and adds a line saying why.
  Pointing at the user's ink bubble shows a pencil (`RepMessageView.tsx`) that turns it into an editor
  (`MessageEditor.tsx`: Enter sends, Escape cancels), disabled while a run is going. Regenerate
  is old Atlas's "Ask it again" key under the last finished answer, beside Copy
  (`AnswerKeys.tsx`); an earlier answer's keys show while the user points at it. A Comeback's
  reply (`session.history`'s `comeback`, the reply's `comeback` in the transcript) never offers
  it: nobody asked for that turn.

- A Comeback's reply says Atlas came back on its own (`Comeback.tsx`,
  `docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md`): above its first
  message a hairline divider with a loop icon and `Atlas came back · <when>` (`lib/time.ts`'s
  `pastWhenOf`: a time on any day, by weekday within the week and by date before it), then
  `Watching: <the Open item>` on one line that fades at the edge; under
  its last message `Next look <when>` (`lib/time.ts`'s `nextWhenOf`, as the Routines page says a next run) while the engine names a
  next check and it is still ahead. One reply holds all a Comeback sent, so it is marked once,
  and only once it shows the user something: a Comeback at work shows only the Status line.
  A Comeback's run going is that reply from the start (`inflight.comeback`, `withSnapshot`),
  dated by when it came (`inflight.comeback.at`):
  `withHistory` joins it only to the stored reply with its id, and the chat reads its history
  again once it ends, which brings the next check the run set (`chat-run-events.ts`). That read
  is of the newest page, while the reply that says Next look may sit above it, on a page the
  chat keeps from earlier this visit: every page carries the whole chat's Next looks
  (`next_looks`, each reply's id and time), which `withNextLooks` puts on every Comeback the chat
  shows, so a later silent Comeback moves it there with the chat open.

- The user's ink bubble (`bubble.tsx`, its correction while Atlas works too) is as wide as its
  widest line once its words wrap, where CSS would give it the whole room and a blank strip.
  Whether they wrapped is the browser's to say: the bubble's height holds more lines than the
  user typed. Only then does Pretext (`@chenglou/pretext`) measure the lines in the bubble's own
  font without laying out the page (`bubble-fit.ts`); its widths sit a hair off the browser's, so
  it never decides a one-line message wraps, and where it reads a wrapped line as fitting it looks
  a pixel narrower for the browser's break. A change in the log's width fits it again. The breaks
  stay where the browser put them, so the bubble keeps its height.

- Compression mid-run: `status.update` `compacting` sets the streaming reply's `note`, which
  the step line says in place of "Reading your ask." (the engine's words); the next
  delta, tool step, `compacted` or the reply's end clears it. Every message stays on screen.
  `compacted` names the newest message compression summarized (`compacted_through`): user
  messages up to it are marked `compacted` (as `session.history` marks them on a load) and lose
  their edit action, and regenerate is not offered when the last user message is compacted.

- `store/sessions.ts` (`createSessionList(engine)`): the rail's `session.list`, fetched when
  the connection opens and on the chat store's `onActivity` (a message accepted, a reply ended);
  each `session.title` event retitles its entry, `rename` sends `session.rename`, `search(query)`
  keeps the latest `session.search` answer in `found` (null when the query is blank), and
  `remove` sends `session.delete` and drops the session from the list and the matches.
  `RailSessions.tsx` is the rail's "Chats", right under the pages and taking the room down to the
  account row: New chat beside the word, then newest first, at most
  fifteen (the open one keeps a row). A chat not yet named reads "New chat" in muted ink, never
  its first message; when its name lands it fades in (`session-name.ts`: `sessionName`,
  `useNameLanded`, held still under reduced motion), and ⌘K finds it by its first message. Its
  name is bold, with no dot and no word beside it, once something of Atlas's
  waits there unseen: a reply it finished or a message it sent (`last_reply_at`, so a step still
  calling a tool never counts, nor a Comeback's words it never sent), even while Atlas still works there; or, where the session's mark says it waits on the user, its question or
  card (`store/seen.ts`, kept on this computer, comparing the engine's own times). A chat whose
  mark says Atlas is stopped on the user (`needsYou`) is named "waits on you" for screen readers,
  with no pause bars; bold alone is something new. The list is read
  again on every message Atlas sends in the open chat (so one read before the user leaves counts as
  seen), whenever a session's mark changes, every 3 s while any mark says working (so a message
  in another chat shows within seconds), and whenever the engine names `chats` in `pages.changed`
  (a chat Atlas wrote in by itself, a Comeback's among them, moves up though no mark changed). Its ⋯ menu (`SessionMenu.tsx`) renames in place (`RenameField.tsx`: Enter or
  leaving it renames, Escape keeps the name) or deletes after "Delete this chat?"; deleting the
  open one takes the user Home. A refused change says why in a toast.

- An answer is GitHub-flavoured markdown while it streams and once it ends: while streaming,
  `components/markdown-repair.ts` closes the bold, italics, code and fences it has opened and
  shows a link's words until its address arrives, so it never changes look at the end
  (`components/markdown.tsx`, old Atlas's answer face in `markdown.css`, which documents share): raw HTML skipped, images
  shown as links, links opened in the user's browser by main (`main/window-guards.ts`). The CSP
  lets the renderer reach nothing outside but sockets, which main narrows as the page loads to the
  engine client.json names and this computer's (`main/window-guards.ts`). A link to a place in the app
  (`#atlas/<page>[/<row>]` or `#atlas/settings/<section>[/<row>]`, as the engine's app map gives
  them) opens that page or Settings section in the main window instead
  (`app/session/place-links.ts`, through `ReplyWords.tsx`), scrolled to the row and marked while it
  washes (`app/shell/reveal-row.ts` finds the element carrying `data-ui-anchor`, waiting a moment
  for a page still reading); one to a
  place the app doesn't have, or outside the main window, is words. A mapped row's element carries
  its anchor (`data-ui-anchor`, or `anchor` on `Row`, `Section`, `HomeSection`), and the app map's
  test fails when one is missing.

- What the user typed but didn't send waits per session (`store/unsent.ts`). The messages follow
  the newest words while the user reads near the bottom, and a new question brings them down. An
  empty session says "Ask Atlas anything"; each finished answer is read out to a screen reader.
  The composer, Home's ask box and the editor share `components/ui/prompt-field.tsx` (Enter
  sends, Shift+Enter a new line, eight lines then it scrolls).

To try On this Mac locally, the switches belong to the app that runs: in development that is
Electron, so allow Electron under Automation, Full Disk Access and Files and Folders.

To try chat locally: the token and `~/.atlas/client.json` as for Dictate (without the token the
engine refuses the socket), `uv run atlas serve` with `OPENAI_API_KEY` set (without it each
reply ends in an error line saying so), then `bun run dev`.

## Compaction and task continuity

Implemented behavior and per-call bounds: `docs/specs/2026-10-11-atlas-compaction-continuity.md`.
All agent surfaces share task-scoped summary coverage and retained source retrieval. A 90-call
quantum emits typed `yielded` with empty wire text, saves progress and fairly resumes the same
task. Task panels show checkpoint generations quietly; chat/meeting remain attached and Compose
keeps its listener through yields and disconnects. Compose submit carries its replay epoch/cursor;
authenticated session resume/replay can observe Compose but prompt/history editing stay chat-only.
Durable snapshots distinguish pending ready/provider retry work from final completion. Stop and
protected/uncertain state fence rewriting and requeue. Persistent stall/backoff evidence is reset
by authenticated Continue/new direction, never by scheduler ticks. Model/tool costs remain tracked.
Routine observations and staged progress/quiet delivery survive automatic checkpoint claims;
explicit Continue/new authenticated direction reconsiders quiet delivery.

## A chat's question

A chat's question is Atlas's SendToUser widget, read from `task.questions` like any question card: its `help_text` under it, each option's description below its label and its primary or danger style retained, and the box for the user's own words only with `allow_custom` (`QuestionCard.tsx`). Chat optional questions (`optional_question_id`, no longer asked) remain answerable during work and after a provisional result. They use exact `task.answer` for typed and spoken answers; their card says research continues and has no Not now/Dismiss that could stop the independent task. Optional cards stay in a stable location after the replies, keyed and cached by exact question identity, so a task update or new reply preserves answer drafts and uploaded files. Correction files remain visible in the transcript. A completed task with unfinished plan items reads Partly done rather than Done.
