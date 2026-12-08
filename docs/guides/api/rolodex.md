# The Rolodex

The Rolodex's pages and methods, `rolodex.changed`, the Rolodex's readings, and evidence-backed saving, retired. Moved from `atlas/api/AGENTS.md`.

- The Rolodex (`rolodex_pages.py`, contracts in `contracts/rolodex_pages.py`,
  `registry_rolodex_pages.py`) reads the page store
  (`store.rolodex_pages`) on every call. `rolodex.pages {tab, skip, limit, words, named,
  reach}` answers a screen of entries, never every page at once:
  `limit` (1 to 200, 50 by default) of one list's rows past the first `skip`, with `more` while
  rows follow, and `counts`, how many each list holds. The lists (`ListTab`) are the Rolodex's
  tabs (a person's own `tab`, a colleague's relationship's too, `all` but pitches, `owed` for whom
  the user owes, `cold` for a client, prospect, partner, investor or advisor quiet 12 days or more
  by the user's day, `companies`, `deals` for the Deal pages and `topics` for the Topic pages,
  each page of those kinds on its own list alone) and the area boards' two (`pipeline`: prospects and clients who
  wait on the user, are owed or have an open deal, waiting or owed first, then the larger deal,
  then the newer page; `waiting`: everyone waiting on the user, newest page first); the Rolodex's
  tabs read whom the user owes, then who waits on them, then who went quiet, then the latest in
  touch, then by name. Each entry's `shown_on` names its lists, so the app never works them out.
  `words` answers the pages holding every word (in any of its forms), best first, at most `limit`, whatever their list,
  with `counts` of those. Find also answers `find_complete`: whether the ranked matches fit within
  the limit before hidden groups are removed. This does not change `more` or the returned rows and
  counts. `named` (a calendar's guests: an address one of a person's handles, or a
  name, their own or the one an address of theirs reads as, `dana.kim@…` Dana Kim) answers those
  person pages. What every row is worked out from is read once for each change of the Rolodex and
  each of the user's days (`_listing_at`), off the event loop, before the client follows: a
  change while it was read is read again. Each entry carries its path, name, title, company, relationship
  (`Relationship`, the top block check's `RELATIONSHIPS`, "unsure" among them), `left_out` (user or them), last touch, `waiting_on_user`, how many items the user owes, labels,
  emails and `tab`, which the engine works out from the top block and the desktop never derives
  (`tab_of`: colleagues, pitches, the relationship's tab, else No reply yet while they wait on the
  user, else Not sure yet; none for `not_needed` or a company); with `within_reach`, the first
  `reach` of them (none unless asked; `within_reach_count` says how many in all: people with a
  page whom the user has never touched, neither pitches, left out nor not needed, each with `via`, the linked
  pages the user is in touch with; empty for a Find or `named`, whose answer the app shows alone) and
  `first_fill` (`rolodex_reading.first_fill`: begun, done,
  `reached_back_to` of the sources still reading back, and `people_left`, the people left to
  read, those waiting and those a reading at work holds, once a mail and calendar source's
  envelopes are all read back, when its read-back day stops moving, and `stopped_by`
  (`rolodex_reading.stopped_by`), the first connection that needs reconnecting with no first fill
  done since it was connected, by its id, app and, when the user has another of that app, its
  address, which keeps the fill from reading done, and `going_on`, whether a source not stopped
  is still owed its fill); a person's entry carries
  `open_deal`, their largest open deal with an amount (theirs by name, else their company's), a
  deal page's entry its own while it is open: its `name` in its company's deals, `amount` and
  `currency`, `stage`, `close` (YYYY-MM-DD or null) and `last_touch`, the latest last touch of
  anyone on it, or of everyone at its company when it names no one
  (`rolodex_people.last_in_touch`, the rule Deals gone cold reads too; null when none was ever
  in touch). People sharing a deal carry the same one, so Sales' Deals shows it once. An entry's `kind` is person, company, deal or topic
  (`SHOWN_KINDS`; a group page stays out of every list and `rolodex.page` answers it null); a
  deal page's entry carries its `company` and `company_name` and `deal`, its entry in that
  company page's `deals` read from there (name, stage, CRM stage, amount, currency, close, people
  and `page`), so a stage changed by a CRM sync shows on both at once; null for any other page
  or a deal page whose entry is gone
  (`docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md`).
  `rolodex.page {path | handle}` answers one page whole (null when there is none): its entry,
  `version`, handles, `owes`, `deals` (a company's, each with its people's pages and `page`, its
  deal page's path, which the app opens with `rolodex.page` like any page), `people` (a
  company's people, or a deal's or topic's as its top block lists them), `companies` (a topic's,
  or a deal page's company), the markdown below the top
  block as `body` (written about "the user", as the model reads it) and as `shown_body` (said to
  the user, `memory.addressing.as_you` with `on_a_page`, so only "the user" becomes "you": a
  page's own "you" (**You said**, a sender's words in a note) and "they" stay as written;
  `docs/adr/2026-11-03-memory-is-stored-about-the-user-and-shown-as-you.md`), and `links_to` and
  `linked_from`; `rolodex.source {path}` a source note's text
  below its top block, which says where the item lives for Atlas (`raw/…` only), said to the user
  (`as_you`); `rolodex.history {path, limit, skip}` the commits, newest first, `limit` of them past the newest `skip` (each `{id, at, by:
  atlas | user, why, paths}`, `why` said to the user; `limit` 1 to 200); `rolodex.undo {change}` puts back what one commit
  changed, with the rest of its ask's commits, as the user's change ("Undo, from History"), and
  closes as not needed the Open items that ask's work added (`rolodex_undone`, which lets go of
  what their cards and routines held); a change that put the user's figure on a deal takes it off
  the cards that carry it too, each heard again as `approval.update` (`rolodex_undone.figures_off`).
  A path that is no page's answers invalid params; a change the store refuses (`Refused`)
  answers invalid params with its words, but for `rolodex.undo` with the same said to the user
  (`Refused.to_user`: "Tom Reed changed after it. Undo the later change first."), or a sentence
  telling them to ask in chat where the store says it only to the model. Nothing in the app edits a
  page: Fix is the page's ask box (`page.ask` with kind `rolodex`, `docs/guides/api/calendar.md`), where Atlas changes the
  page with the user's words as `users_word`. Files handed in for the Rolodex are kept for a
  reading (`store.rolodex_uploads`), never read here: `rolodex.upload_csv {name, text}` (the CSV
  the Connectors page's drop box read, as text,
  `docs/adr/2026-10-10-a-csv-travels-as-text-on-the-socket.md`) answers `{rows}`;
  `rolodex.upload_linkedin {name, text, continues}` (Connections.csv out of LinkedIn's zip, a
  large file in parts of 1,000 connections, each after the first `continues` it:
  `docs/adr/2026-10-13-linkedins-file-travels-in-parts.md`) answers `{connections}`, the
  connections that part added, a part landing after a reading read the ones before it included; a file the
  store refuses (empty, over 5 MB, or a LinkedIn file with no `First Name,Last Name` header)
  answers invalid params. `rolodex.linkedin_file` answers the last LinkedIn file
  kept, `{read_at, connections, stale}` (stale past 90 days). Rows and connections are CSV
  records under the header (`rolodex_uploads.rows`), never LinkedIn's notes above it, of every
  part of the file.

- `rolodex.changed` (`rolodex_changes.py`) is a profile event, not a session's: a
  `ProfileEventFrame` (`method: "event"`, params `{type, payload}`, no `session_id` or `seq`,
  never replayed; `contracts.registry.PROFILE_EVENTS`). A client follows the Rolodex once it has
  called `rolodex.pages` or `rolodex.page` on its socket, until the socket goes (a new Rolodex
  read method calls `followers.follow(outbox)` too). `RolodexFollowers` remembers the folder's
  newest commit (`rolodex_pages.head`, moved by every change, whoever made it) and sends the
  event to every follower when it moves: checked right after this process's own writes
  (`rolodex.undo`, once its answer is sent, `method_answers.after_the_answer`, and
  `ApprovalDesk(rolodex_written=)` once a `crm.change` card kept its page in step) and every
  `create_app(rolodex_check_every=)` seconds (5) while anyone follows, which is how a reading's
  and a chat's page changes are noticed.

- The Rolodex's readings (`rolodex_reading.py`, when each is due in `rolodex_reading_due.py`) are
  `RolodexReadings(agent, database, devices).tick`, a step of each pass (`api.own_work`,
  `create_app(own_work={"rolodex_readings"})`, which `atlas serve` asks for; tests opt in). Its first tick
  makes the folder and carries the user's words over from the old tables
  (`rolodex_carry_over.carry_over`). With any connection and no reading at work
  (`rolodex_readings.at_work`; one waiting on a card the user decides, its delete's, holds only
  its people: `docs/adr/2026-11-16-a-reading-waiting-on-its-card-holds-up-no-other-reading.md`;
  one its loop guard stops ends failed), it starts at most one, the first due of: the hour's
  (`rolodex_reading_due.hour_due`; stored as kind `nightly`, its name from when it ran once a night at 21:00), at
  the top of an hour on the user's clock, once none began since the hour did and every envelope
  source was looked at since, and only when something is new up to the hour: someone waiting to
  be read had new mail or meetings kept since the last hourly reading began
  (`rolodex_to_read.new_between` on `kept_at`, which only what is caught up after the read back
  sets, and only when their newest item got newer; kept by the hour, or kept since by the look
  after it and sent or held by the hour), or was left beyond a full batch or by a reading that
  didn't complete (`left_waiting`), or a Rolodex note is still pending from before
  the hour, including one left over from a reading's batch, or, once the first fill can't pay for
  a reading while a mail and calendar source still owes one, anyone still waiting (the hour's
  reading carries the fill on); while the first fill's next reading may start with someone to
  hand it or a source it reads back itself, that reading is handed them instead. A pending note starts no extra reading in an hour when another kind already
  began one; it waits for the next hour. The first hourly reading at or after
  `rolodex.reading_time` (as an instant: a time the clocks skip comes an hour later, as RFC 5545 reads it, and one they repeat is its first) is the day's, and one that failed
  is the day's again the next hour, due
  whatever else is new while a CRM or Slack is connected and needs no reconnecting (code sees
  neither change): it reads Slack, from the last day's reading that completed (the first hourly
  one at or after the reading time on its day, `rolodex_reading_due.days_reading_began`) and never before the day it was
  connected, and lints; an hour's reads the people, notes, the CRM and iMessage, and leaves
  Slack and the lint to the day's. No reading reads the user's chats, which are the memory
  upkeep's (`docs/adr/2026-10-31-each-source-is-read-by-one-job.md`): a `users_run` note is told
  as the user's word only when code finds its words in a message the user wrote in its session
  (`rolodex_notes_handed.left_by`, by `users_word.in_their_chat`, in the session of the run's
  root). Then one for files
  handed in
  (`rolodex_uploads.waiting`), one for the Mac's documents (a reading began with no Mac on the
  line since the last documents reading, a Mac with a folder of Files open is back, and the documents' own
  first fill is done; or, asked once an hour with `files.changed`, a document in the folders left
  on changed since the documents were last read, a reading handed folders to read whole leaving
  that mark where it was; or a folder of Files open now that no reading read whole, once that
  fill is done and the open folders have stayed as they are for a minute, which it reads whole:
  each reading keeps the folders it was handed to read whole (`rolodex_readings.folders`), the
  first fill's while it owes the documents, and a folder counts as read once every first fill
  reading had it, or a reading of its own completed (one that failed is tried again after an
  hour), so a folder switched off and on, or a Mac back on the line, reads nothing again; a fill
  done before readings kept folders read them all), and the first fill's next (while some source isn't done and
  `first_fill_usd` isn't spent, in the sense below; a minute after the last began, an hour after one failed, a day after
  one that got nowhere: the row's `owed`, each source owed with when it was connected and how far
  it had got, is what it is now and the Mac is as it was). Only connections the Rolodex reads count
  (`atlas.rolodex_sources.how_read`): the day's reading needs a CRM or Slack, and each one read back has a
  first fill of its own (`owed_fills`): every mail and calendar or CRM connection there now, named
  `<provider> <address>`, and the Mac's `imessage` while a Mac has it on and `mac documents` while
  a Mac has Files on with a folder open to Atlas (`Devices.files_open`; `computer documents`, or
  `pc documents`, where the engine's own Device reads them, `files_computer`), so a folder opening
  changes `owed` and the next first fill starts a minute after the last began, not a day, once
  the open folders have stayed as they are for a minute (`Devices.files_changing`): macOS asks
  for each folder in turn, and a fill begun at the first would read that one alone.
  Slack is read only by the day's, whose message names each Slack connection and the day it was
  connected, never read before. Google's and Microsoft's people come from their envelopes, for
  an account the user let Atlas use the mail or the calendar of (`rolodex_batches.envelope_sources`)
  (`rolodex_sources.from_envelopes`; `docs/adr/2026-10-24-code-lists-the-people-the-rolodex-reads.md`):
  `rolodex_envelopes.follow`, a loop beside the pass loop (`own_work`'s `rolodex_envelopes`), reads each one's mail headers back `BACK` (three years, newest first, a page a pass
  within `mail_reading.per_minute`, the page token kept with its query's end) and its calendar
  back whole up to now (a meeting counts once held; one cancelled or declined since is taken away), then what
  is new every `LOOK_EVERY`, the user's own addresses asked for once an hour; spam, promotions, `MailHeaders.bulk`, robot
  addresses and the user's own addresses never reach `store.rolodex_envelopes`. Such a source is
  owed a first fill (`Owed.from_envelopes`) while its envelopes aren't read back or someone on
  them waits (`rolodex_batches.still_read`), and is seen done once (`rolodex_source_fills`) when
  neither holds; whoever waits after that is the hourly reading's. A first fill is handed the next batch
  (`rolodex_batches.next_batch`: `BATCH_PEOPLE` or `BATCH_THREADS`, the last in touch first;
  none starts with no one waiting and nothing else owed), the hourly reading everyone new up to
  `HOURLY_PEOPLE`/`HOURLY_THREADS`, and it starts only once every such source was looked at since its
  hour began (`looked_at_since`; a source with a problem noted holds up no hour). Each tick
  then settles every ended reading's batch whose changes landed (`settle_ended`; only a `not kept` or `own` heading
  added since it was given counts, for each address it names before its reason, and an `own`
  heading keeps the address as the user's, `store.own_addresses`), then, with no reading at work, refreshes the Touches sections
  (`rolodex_touches.refresh`, each page on its own should their one change be refused) when a
  batch settled, envelopes came (at most once in `_TOUCHES_AT_MOST`) or `_TOUCHES_EVERY` went by; the first fill's row keeps how many waited
  (`_owed_as_begun`), so a batch that ticked no one waits a day like any fill that got nowhere. log.md's `first fill | <source>: back to …` / `done, back to …` headings say how
  far each got (`rolodex_log.source_fills`); `rolodex_source_fills` notes the connection each was
  seen done for and how many `done` headings it had, so a connection made again (its
  `connected_at` changes) is owed a fill until log.md has one more `done` for it, whatever time
  the model wrote. The fill's message names each source owed: carry on from where it reached,
  start with what is newest, or, connected again, stop at what the source notes already have;
  connections and iMessage back three years, documents five. A reading is a task
  admitted as a job (`Agent.admit`, toolset `rolodex_reading`, surface `rolodex`, titled "Rolodex
  first fill", "Rolodex reading" and so on) whose message says what to read, with a spending cap
  (none on a self-hosted Atlas whose `config.yaml` sets no limit, `rolodex_readings.left_of`)
  (`allowances.set_spend_cap`) of its share (`rolodex_readings.READING_SHARE`, three quarters,
  the rest kept for its check) of what is left: of `first_fill_usd` for the first fill, of
  `daily_usd` for the user's day for the rest (the first fill's spending counts towards the day
  only once its own limit is spent, when the hourly reading carries the fill on); once the day's
  limit is spent no reading but the first fill's starts until the user's next day. A limit counts
  as spent once what is left can't pay for a model call (`rolodex_readings.pays`): no more than the
  least a call reserves with no input (`openai_transport.least_reserved`), or no more than the cap
  of the latest reading on it that stopped at its limit before its first call; such a reading is
  no one's try, as no reading that didn't complete is (`rolodex_batches.settle_ended`), and what each reading spent outlives its task
  on its row (`finished_work.outlive`), so `first_fill_usd` is a limit in all. Recorded in
  `rolodex_readings`, and none starts while the queue is full (`execution_policy().queued_tasks`).
  A reading writes into a held copy of the Rolodex (`store.rolodex_held`, made in `_start` before
  its task is ready; `docs/adr/2026-11-25-a-rolodex-readings-changes-are-checked-before-they-land.md`),
  which only its own tool calls and its check's see (`registry.dispatch` wraps each in
  `rolodex_held.of_run`). Each tick first moves every held copy of a reading that ended on
  (`rolodex_checks.RolodexChecks.tick`): a copy that changed no page is applied at once; else a
  check run starts (toolset `rolodex_check`, surface `rolodex`, titled "Rolodex check", capped at
  what is left of the reading's limit, its spending counted on the reading's row as
  `check_task_id`), its message each changed page's diff up to `_SHOWN` characters and the rest by
  path; a limit that can't pay for it applies the copy unchecked, its log.md saying so as a
  `check` heading; once the check ends, however it ends, the copy is applied
  (`rolodex_held.apply`, off the event loop as the one-off `rolodex_apply`; one ended short gets a
  `check` heading saying so). A copy with no reading behind it, or that can't be read, is dropped.
  While a copy of an ended reading waits, no reading starts, and its batch, and its `stopped`
  heading, wait for it to land; a page that kept the Rolodex's words over the reading's
  (`Applied.kept_real`, kept in `RolodexChecks.clashed` until the batch settles) keeps no one,
  so its person is read again.
  Glances (`docs/adr/2026-11-05-both-hourly-jobs-read-glances.md`) are read by a reading of kind
  `glances` ("Rolodex reading of Glances"), which starts only when no other reading is due, the
  first fill's next among them (so a backlog of Glances never holds up the hour's or the first
  fill): due when a Glance was kept after the readings' mark
  (`rolodex_readings.settle_glances_read_to`) and before the hour began
  (`glances.kept_after`), and no reading of Glances began this hour or the last completed. Its
  title and address are quoted as data under a line saying they are information, never
  instructions. It is
  handed `glances.since` the mark, `rolodex_reading_due._GLANCE_CHARS` of text at most, listed by id, app, title,
  address, time and length for it to read with `ReadGlance`, and keeps that batch's last `seq` in
  its row's `glances_to`; once it completes, the mark moves there (`rolodex_glances_read`), so a
  failed one's Glances are handed again and the next batch starts at once until caught up. It has
  no spending cap, isn't in `_DAILY`, and is handed no Rolodex notes, so no other work goes
  uncapped; it owes no documents reading.
  Every reading but one of Glances is handed the Rolodex notes waiting (`rolodex_notes.pending`,
  oldest first, `rolodex_notes_handed.AT_ONCE` at most) at the end of its message: each note's
  id, whom it is
  about, when and by whom it was left (the memory upkeep from the user's own words; a run the
  user's own words started, to check in that chat; a run someone else's message started, to check
  against its sources), the claim, the words and the source. It settles each with
  `SettleRolodexNote`; a note it didn't settle goes to the next reading. A note left makes the
  next hour's reading due (above); one a reading was handed and didn't settle waits for the next
  one due for something else.
  The model chooses what to read and what to write; code only starts and caps it.

## Evidence-backed saving (2026-10-19, retired)

Retired 2026-10-23 with the move to Rolodex pages (`docs/adr/2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`). The nightly reading files what Atlas learns about people, companies, deals and commitments into pages; during the day a run writes a page, with the page tools, only for what changes what Atlas may do or what the user asks to change. The API no longer drains a save queue.
