# The Rolodex

The Rolodex's folder and its guardrails: who writes pages, Rolodex notes, `rolodex_pages.write` and its refusals, overviews, History and undo, the index, the user's own addresses, readings, uploads, forgetting, envelopes and Touches, carry-over, Worth and the month's worth, the Trail's reads, side calls and CRM changes kept on pages; and the two retired reading flows. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

- The Rolodex
  (`docs/adr/2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`) is a git repo of
  markdown files at `paths.rolodex_dir()` (`$ATLAS_HOME/rolodex/`): `RULES.md` (first written from
  `store/rolodex_rules.md`, `rolodex_pages.first_rules`), `index.md`, `log.md`,
  `people/<slug>.md`, `companies/<slug>.md`, `groups/<slug>.md` (a Group page: a team or a
  buying committee, its top block's `members` the person pages it links, `company` the company it
  belongs to; no handles; read by the page tools, kept out of the app's `rolodex.pages` and
  `rolodex.page` until the wire contract names the kind), `deals/<slug>.md` (a Deal page: a deal
  with a story; its top block's `company` and `deal` name its entry in that company page's
  `deals`, which links it back with `page` and stays the one home of its stage, amount, currency,
  close and next step, which `parse_top_block` refuses on a deal page; a new deal page, or one
  naming another entry than it did, whose company page as the change leaves it holds no deal of
  that name linking it is refused, `rolodex_deal_pages.entry_problems`), `topics/<slug>.md` (a
  Topic page: work two or more people with pages share, its `people` and `companies`; a chat
  makes one whenever the user asks), each folder made with its first page, never ahead
  (`rolodex_top_block.FOLDERS`, the one list every page path pattern reads;
  `docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md`) and source notes at
  `raw/<yyyy>/<mm>/<id>.md`. The model writes every file, but only in a run the user's own words
  started (chat, Compose, their discussion of a card) or a reading: every other run leaves a
  Rolodex note (`store.rolodex_notes`, table `rolodex_notes`: `leave` with whom it is about, its
  kind, the claim, the exact words, the source and `left_by`, `users_run`, `upkeep` or
  `outside_run`; `pending`, oldest first; `settle` as `applied` or `rejected` with why and the
  reading's task, `NotPending` otherwise; `settled`; `forget_all`), and each reading, of any kind,
  is handed up to 30 notes waiting in its message (`api.rolodex_reading`), which RULES.md says how
  to treat (`docs/adr/2026-10-30-only-the-users-own-runs-and-the-reading-write-rolodex-pages.md`).
  The message says a `users_run` note is the user's word only when code finds its words in a
  message the user wrote in the session of its run's root, never a Subagent's assignment, which
  its parent's model wrote (`users_word.in_their_chat`, as `users_word` reads them, which
  `api.rolodex_notes_handed.left_by` asks; `LeaveRolodexNote` keeps the root's session): the
  reading reads no chat.
  A reading hands a lasting fact the user wrote in an email they sent or a Slack message to memory
  with `SubmitUserFact` (`tools/memory_you_said.py`), never writing USER.md or MEMORY.md, and never
  a Glance, which the upkeep reads itself: from Glances a reading writes only what they show about
  other people and companies, as seen, its source note's top block `where: glance <id>` (RULES.md,
  Glances); `rolodex_page_checks.glance_problems` refuses a line marked **You said**, in any form
  a model writes it (`**You said:**`, `__You said__`), that cites such a note.
  index.md is also in the prompt of every run with the Rolodex's tools but the reading's and the
  financial run's, cut to a budget with the most recently in touch first and everyone else named
  under their company, and a page added mid-chat is told in the Task note (`harness.rolodex_index`,
  `docs/guides/harness/memory.md`).
  Code keeps only the guardrails, in `store.rolodex_pages`, the only way
  into the folder (`ensure_folder` makes it, with RULES.md, index.md and log.md as its first
  commit, on first use, and again when a stop left it without that commit; `git` runs with no
  global or system config). `write(changes, *, by, why,
  users_word=)` checks every `Change` (a path, its whole new text or None to delete it, and
  `base`, the version it was read at, None for a file that must not exist yet) and writes them all
  as one commit (the message is `why`; trailers `By:` atlas or user, `Users-Word:` and, from a
  reading, `Reading:` its task, which `changed_by` reads; line ends written as `\n`, while a file an older release left holding `\r` reads as git keeps it, `text_in`), one change
  at a time across processes (`one_change_at_a_time`, a lock on `paths.rolodex_lock()`), or raises
  `Refused` with why, in words the model acts on, writing nothing: a path that isn't one of the
  folder's or is too long a name for a file (247 characters before `.md`), a `base` that isn't
  the file's version now (read again), a delete of a file that isn't there, a deleted RULES.md,
  index.md or log.md, text holding half of a character (a lone surrogate, which no file can
  hold; in `why`, `users_word` or `ask` a NUL too, which no commit can), a page whose top block
  fails `rolodex_top_block.parse_top_block` (the YAML fields of its kind, a number read only as plainly written so `007`, `+14155550100` and `.inf` stay words, `relationship` and a
  deal's `stage` from their sets, a deal amount with no currency, a date the calendar doesn't
  have, named by its field: `last_touch is 2026-11-31, a date the calendar doesn't have`),
  a change to `left_out` or `labels` without `users_word`, a handle another page holds unless the
  same change takes it off there (so a merge is one change), a change that changes nothing, a
  file of any kind holding `[REDACTED]`, the mark `text_security.redact` puts in the model's
  reads where words look like a credential, more often than it did (`scrubbed_problem`, pointing
  to an edit that leaves those lines out), or leaving out words the scrub hid from the model on a
  line it was handed, unless `users_word` names that line by its words before the mark
  (`hidden_problem`;
  `docs/adr/2026-11-16-a-rolodex-write-never-stores-the-scrubs-mark.md`), and
  (`store.rolodex_page_checks`, on a page's own words: below its top block, the Touches section
  aside) a page with no `Uncertainties: <what is unsure>` line of its own, when the page is new or
  the change changes its words (a page from before the rule stays readable and takes code's
  changes to its top block and Touches; it needs the line once its words change), and a quote
  (words between straight or curly double quotes, an inch mark like `27"` none) the change adds
  on a line citing source notes (`raw/…` paths, as links, in code or alone, with or without `.md`)
  whose words are in none of them as the change leaves them (case, spacing, quote marks, dashes,
  bold and italic marks, `>` markers and end punctuation aside; `...`/`…`, bare or in brackets,
  parts in order; a cited note that doesn't exist refuses too); an Uncertainties line counts bold
  or as a list item, never inside fenced code. A top block's `overview` over its limits
  is refused on every write, `from_code` too (`store/rolodex_overview.py`: who ≤ 40 words, at most
  three standing points of ≤ 25, next ≤ 20, each section preview ≤ 12;
  `docs/adr/2026-11-07-a-rolodex-page-leads-with-a-short-overview.md`). Code writes it ahead of
  the page's first open (`docs/adr/2026-11-17-atlas-writes-a-pages-overview-ahead.md`):
  `api/rolodex_overviews.py`'s loop, the engine's own work `rolodex_overviews`, looks whenever
  `head` moves, and once as it starts (every existing page then), for the most recently updated
  shown page (`rolodex_top_block.SHOWN_KINDS`) with none or one whose `of` fingerprint no longer
  matches the page's words, and writes its overview, one page at a time; `rolodex.page` asks for
  a page opened before its overview landed, through the same `write`. Either asks the side model
  once per version of the words in the process, whether or not the call worked (an answer over a
  limit is asked again once, naming it, and a preview still over is left out; a point or section
  that isn't an object, or whose lines aren't text, is left out, as DeepSeek, which doesn't keep
  to strict mode, once sent one; the call is given
  the page's heading, name, title and company as `rolodex.page` shows them, to say what it
  doesn't; an answer saying nothing at all, no `who`, standing, next or sections, means the page
  says nothing more, and is saved with its `of`, so no later start asks about those words
  again, as a change History leaves out (`write(in_history=False)`), while `rolodex.page` shows
  it as no overview; an answer with other lines and no `who`, or one saying nothing only once
  its long previews are left out, is asked again for its `who`), and
  saves on the page as it is then while its words are still the ones the overview was written from
  (`write(base=)`); a stale one is never sent. `rolodex.page` marks each `owes` item `lapsed`
  after 21 days since the page's last touch unless its due date is still ahead, and then sends
  the overview's `next` as none unless something owed is still due ahead: an overview is written when the words change, not as time passes, so the page read
  is where time is counted. `store/rolodex_sections.py` folds the body
  into the sections `rolodex.page` sends, word for word. `write(from_code=True)` skips those two:
  pages code makes from what it verified (`crm_person`, a new Left out page, carry-over) and an
  undo, which puts back what the folder held. `check(changes, why=, users_word=)` makes every
  check `write` would, writing nothing, so a delete waiting on the user's card is refused before
  it (`tools/rolodex_pages.delete_refused`). A change that deletes a page also takes that
  page's line out of index.md (the line linking it first, by `[[…]]` or a markdown link, else
  naming it first, never as the end of a longer path: `rolodex_index_lines.index_entry`, the rule the prompt's index
  reads lines by too; with the indented lines carrying it on), whether or not the change writes
  index.md itself, in the same
  commit, so the index never links to a page that is gone and an undo puts the page and its line
  back. A version is git's blob id of the text (`version_of`), so History and a read agree. `store.rolodex_history`:
  `history` (newest first, of one path or all) and `undo` (a new commit putting back what one commit
  changed, with every other commit of the same `Ask` trailer, `write(ask=)`: one user's ask
  written page by page undoes whole; refused when a file changed after it outside that ask,
  though never for what code alone keeps on a page, its top block's `overview` and its Touches
  section, which `store/rolodex_undo.py` sets aside: the page keeps the Touches it has now; of index.md, a shared file each of whose lines
  is a page's (`rolodex_index_lines.index_lines`), it puts back or takes out only the lines of the pages
  it changed there, refused only when one of those lines changed since; a page one of those
  commits deleted on the user's word comes back with the mark that delete left lifted,
  `rolodex_forgotten.left_by` passed as `write(undoing=)`, which lifts those marks and no other,
  whatever `users_word` names; each of its refusals carries `to_user`, the words History shows) are
  the repo's commits; `ask_of` names a change's ask, whose added Open items an undo closes
  (`store.open_items_undone`); `rolodex_pages.head` is the newest. A deal page's History also
  holds the changes to its own figures, written to its deal's entry on its company page and
  never to its file (`rolodex_deal_pages.entry_named` before and after each commit that
  changed the company page, which the deal page's History walks with its own); a change to
  another deal of the same company, or to the company's words, stays out.
  After each commit `rolodex_page_index.refresh` reads the changed pages into the throwaway
  SQLite index (`paths.rolodex_index()`: each page's top block, its handles as `normal_handle`
  compares them, its links and its words for FTS, read in one Unicode form with each Chinese or Japanese character a word and each phone also by its digits from any point, as a search is), which nothing else writes and which is rebuilt
  whole from the files when it is missing, damaged (no sound database) or behind `head`, leaving
  out a file that is not UTF-8; `search`, `listed`, `indexed`,
  `page_for_handle` and `links` read it. The rest of the engine asks of the pages through
  `store.rolodex_people`: `page_for_address`, `name_of` and `names_of`; Left out (`left_out_pages`,
  `left_out_of`, and `leave_out`, which writes at once, making the page when there is none, since
  a send never waits for a reading); deals (`deals`, `deal_by_key`, `deals_of`; a deal's key is
  `companies/<slug>.md#<deal name>`); CRM links (`crm_account`, `accounts_of`, `crm_links_of`,
  `crm_links_in`) and the only other writes code makes, keeping a page in
  step with a CRM change the user asked for (`link_crm`, `crm_person`, `update_deal`) or a figure
  the user gave a card of a deal (`update_deal(by="user")`, `approvals.card_worth.onto_the_deal`:
  the deal's amount and currency, its `source` "You said on <day>"). A new amount is said in the
  page's words in the same change, wherever they state the old one as a sum of money, spelled as
  they spelled it (`rolodex_figures.respelled`: "US$40,000" reads "US$30,000", "$40k" "$30k", "a
  40k pilot" "a 30k pilot"; a sum is a figure beside a sign or an ISO 4217 code, or one in
  thousands or millions no unit word follows; a count, "40k seats" and "PO 40000 IBM units"
  among them, a date or a quote that matches stays; the figure matching
  `tools/rolodex_still_said.py` shares), unless another deal of the company or of its people has
  the old amount too, when the words can't tell whose it is and wait for the next reading; and so
  in the words of the deal's people's pages and the index's lines for them and the
  company (`_said_again`; a page lacking its Uncertainties line, the company's own included,
  keeps its words for its next reading while the deal takes the new amount), so
  Undo puts all of them back, as the user forgetting that figure on a card does
  (`card_worth.forget`); and the
  user's own addresses (`rep_addresses`, `outside`). Those come from `store.own_addresses`, the one
  place that knows who the user is (`of_the_user`): every connected account's address, the
  addresses kept as the user's in an account (`rep_aliases`: its send-as addresses, kept as
  `mail_reading.available_addresses` reads them, and one the Rolodex's reading ruled the user's
  own with an `own | <address>: <why>` heading, kept by `settle_ended` for each account it is on),
  and the emails of the Vault contact labelled "Me". Discovery, the envelope reader and the list
  of people to read all ask it, so the user is never a contact. `store.rolodex_rules` is what an address says
  alone (whether it is one, free mail, robots' mailboxes, company domains) and `folded`, how words
  compare. `store.rolodex_log` reads log.md's headings (`## [<when>] <kind> | <what>`, RULES.md):
  the `first_fill` (begun, done, how far back it reached) and lint's grades as
  `accuracy`, which `atlas rolodex accuracy` prints (`accuracy_said`). Each reading is a row of
  `rolodex_readings` (`store.rolodex_readings`: its kind, `first_fill`, `nightly` (the hourly
  reading, named when it ran once a night), `documents`, `upload` or `glances` (with `glances_to`,
  the last Glance's `seq` it was handed; `settle_glances_read_to` moves the mark to the furthest
  of one that completed, kept in `rolodex_glances_read`, and returns it), its task, the user's day it
  began on, whether a Mac was on the line and, for a first fill, the sources it began owed and how
  many people waited (`owed`), and the Files folders it was handed to read whole (`folders`,
  read by `folders_handed`; `documents_last_read` leaves out a reading of those alone; its check's task, `check_task_id`); `spent` sums its and its check's tasks' `spent_usd`, or the row's once a task went; `documents_owed`, `at_work`,
  `last_began`, `recent_completed`, `ended_as`); the list of people to read is
  `store.rolodex_to_read`, whose
  `kept_at` (when someone's newest item got newer in what is caught up after the read back) is
  what makes an hour's reading due (`new_between`; `left_waiting`, someone left beyond a full
  batch or by a reading that didn't complete); the run is a quiet run of
  Atlas's own, toolset `rolodex_reading` and surface `rolodex`, started and capped by
  `api.rolodex_reading` (`docs/guides/api/rolodex.md`). A reading writes into its held copy
  (`store.rolodex_held`, `docs/adr/2026-11-25-a-rolodex-readings-changes-are-checked-before-they-land.md`):
  a git worktree of the folder on branch `held/<its task>` under `paths.rolodex_held_dir()`, with
  its own page index (the folder's copied in), which `paths.rolodex_dir()` (with no home given)
  and `paths.rolodex_index()` point at inside `held` (`paths.ROLODEX_HELD`), so no caller changes
  and a chat never sees it; its check (toolset `rolodex_check`, `api.rolodex_checks`) works in the
  same copy (`rolodex_readings.held_by`). `apply` lays the copy's commits onto the folder one at a
  time through `write`, keeping each one's `By`, `Users-Word`, `Ask` and `Reading`, under the
  lock throughout (`store.rolodex_lock`, which takes itself again): per file a three-way merge
  from the file before that commit, a page both sides changed in the same place keeping the
  folder's words (`kept_real`), log.md and index.md keeping both sides' lines; a commit a
  guardrail refuses goes a file at a time, leaving out only the files refused (`refused`; a
  person forgotten meanwhile). Never a git merge in the folder: plain git leaves conflict
  markers in a page. `drop` throws a copy away; Forget and Forget everything drop every copy
  before they change anything (`drop_all`), and a reading still at work makes a fresh copy at its
  next call (`held`). Files the user hands in for the Rolodex (a CRM's
  CSV export, LinkedIn's connections file) are `store.rolodex_uploads`: kept as they came in
  `paths.rolodex_uploads_dir()` (0700; `save`, a later part of a LinkedIn file with `continues`, onto one no reading read yet, else on its own, counting the rows of the parts before it; each file's record written whole),
  `waiting` until log.md says `upload | <id> read`, and read by `lines` a few at a time. Forgetting
  is `store.rolodex_forget`: `forget(lines=, pages=, why=)` takes every line holding the words out
  of every file and the pages named, with the source notes holding the words, out whole (a page's
  words are a link to it in any form, its handles (a phone however written, as a forgotten line
  that is a handle is), a company's domains, and its names however
  spaced, across a line break too; not a name that only repeats a handle, nor a name in a kept
  namesake's page or a line linking it, nor a line of RULES.md Atlas ships, and a page holding
  none keeps its version, as does every top block field holding none, null ones included: `docs/adr/2026-11-16-a-forget-takes-what-names-them-and-nothing-of-anyone-else.md`), then
  writes the folder's history again without them (changes keep their order, who made them
  (`By:`), their `Ask:` and their words, not their ids, so an undo named before it is refused; a
  why that held the forgotten words reads "A change since forgotten", the forget's own "Forgot
  what the user asked", and a `Users-Word:` that held them goes) and rebuilds the index. It
  rewrites only the files it changes, each whole, so a reader that takes no lock finds no page
  missing or cut off; only the moment its new `.git` takes the old one's place is not covered. Every
  page it keeps still passes `parse_top_block`: an `overview` holding the words goes whole, for
  code to write afresh; a deal or an `owes` entry that loses a field it needs goes whole; `kind`
  and `left_out.by` stay as written; a deal page whose company or entry is forgotten goes as a
  page named in `pages` does; a group page left with no member goes as a page named in
  `pages` does, with every line linking to it (index.md's among them); and a forget that would
  still leave a page failing its check raises `Refused` naming it, before anything is written
  (a page that already failed doesn't stop one). `forget_everything` deletes
  the folder and its index (`rep.forget`), and `exported_files` is the folder as it stands
  (`rep.export`'s `rolodex`). `forget` and `forget_everything` keep whoever is Left out whose page
  goes, or whose handle is forgotten, as a page of those handles alone, Left out
  (`rolodex_forgotten.left_out_record`), and return how many they kept; such a record is never
  touched by a later forget, so forgetting again keeps no second one. What the user said to
  forget is `store.rolodex_forgotten` (`rolodex_forgotten`, a mark of a `kind`: `person`, each
  forgotten person page's names and handles or a handle forgotten alone; `company`, a forgotten
  company page's names and domains; `group`, a group page's names; `deal`, a deal page's names;
  `topic_page`, a topic page's names (never `topic`, the marker's kind); `words`, a forgotten line that
  is no handle alone; `topic`, a "don't relearn" marker, the label of each wording one Forget
  took (`of_topics`, `markers`, `keep_marker`, `topics_in`); `mark`, which keeps no mark twice,
  `brought_back`, `words_brought_back`, `people_named`, `named_in`, `only_left_out`,
  `is_forgotten`, `lift`, and
  `forget_all` on Forget everything). The list of people to read leaves forgotten people out, the
  Touches leave out forgotten people and any thread or meeting whose line would name anything
  forgotten (a line, a person by full name or handle, a company: `naming`), and
  `rolodex_pages.write`, every write's one way in, checks: a person or company page holding a
  marked handle or domain, or going by a marked name however written (`goes_by`: "Reed, Tom" and
  "Tom A. Reed" go by "Tom Reed") unless it is a kept page (a handle shared with another kept
  page, or the name and a handle it already had; a page that takes the name only now, a record
  of an address alone among them, is none), and any file
  that would newly hold a forgotten line, or newly name a forgotten person in its words as
  `named_in` reads them (`people_named`: a full name or handle, never a first name alone, a name a
  kept page or the page itself goes by aside), are refused unless `users_word` names what was
  forgotten (`rolodex_forgotten.asked`: its line, a handle or a name), which lifts that mark and
  no other (naming a person on another page lifts none); an undo of the delete that left a mark
  writes what it puts back (`undoing`);
  a forgotten person left out (`rolodex_people.leave_out`, by their address or, at a new address,
  by their name) keeps a page of their address alone, Left out (`only_left_out`), which lifts
  nothing, and no Left out is searched for a forgotten line (`outside_left_out`), so an opt-out
  is never refused. `UpdateMemory` refuses a fact naming any of them (`named_in`: a person
  by a full name or handle, never a first name alone) unless the user's own word in their chat
  asks for it (`users_word` naming it, which lifts the mark) (`docs/guides/tools/memory.md`,
  `docs/adr/2026-10-25-a-forgotten-person-stays-forgotten.md`). The envelopes of the user's mail and calendar are `store.rolodex_envelopes` (`rolodex_items`
  and `rolodex_item_people`: each email's and meeting's who, when, subject and thread, never a
  body, and each meeting guest's answer to its invitation, which a reading's batch line says when
  it wasn't yes (`rolodex_batches._meeting_lines`: "they never answered the invitation", so
  RULES.md can tell a guest invited from one met); `rolodex_envelope_reads`: how far each connection's mail and calendar is read, begun
  again back to the newest item kept when the connection is made again). Everyone on them is the
  list `store.rolodex_to_read` (`rolodex_to_read`: read up to their newest item once a reading
  gave them a page or a `not kept` heading, its address bare or after their name, however many of
  their threads it read (`rolodex_threads_read` keeps how far it got); `TRIES` tries otherwise
  until something new comes, a reading that didn't complete (one that ended before its first
  model call among them) ticking off only those whose page a change of its own wrote and counting
  no try (`rolodex_batches.settle_ended`); a forgotten person never, nor named beside another's
  meeting, the
  user's own addresses never, nor someone only ever on mail a third party sent, such as an
  invitation's other guests, whom RULES.md gives no page; someone the user only met is listed and
  can get a page). Mail in Gmail's Updates, Social and Forums tabs (`MailHeaders.services_tab`)
  is kept, its item marked `services_tab`, and lists its sender only once the user wrote to them.
  A person's page ends with `## Touches from mail and calendar` (`store.rolodex_touch_section`), which `store.rolodex_touches.refresh` writes
  from the envelopes (`rolodex_pages.write(touches=True)`); any other write keeps the section the
  page had (a heading that ends the page included, once), and words under that heading on a
  company or group page, which keeps none, are its own. `rolodex_pages.upgrade_rules` gives a folder whose RULES.md is one Atlas shipped
  before (`rolodex_rules_shipped.SHIPPED_BEFORE`, by version, every version `rolodex_rules.md` has had) the rules it
  ships now; add the old version there whenever `rolodex_rules.md` changes. `store.rolodex_carry_over.carry_over` copies the user's own words from
  the old Rolodex's tables onto pages once, before the first fill (labels, notes and corrections,
  Left out and why, what they said someone is, colleagues, CRM links; merges don't carry, as pages
  are made afresh), and marks log.md so (`carried_over`). Those tables (`OLD_TABLES`) stay in
  the database, unread otherwise, until a later migration drops them; Forget everything empties
  them (`forget_old_tables`) after carrying them over, so whom they left out stays Left out.
  Legacy deal stakes (compatibility evidence, not canonical financial value) use `store.worth`,
  read from the deals on the Rolodex's company pages (`rolodex_people.deals`/`deals_of`), never the
  old tables: `book_of` (Grow for new business, expansion, upsell, upgrade, cross-sell or add-on;
  Save for renewal or retention, or another deal whose company page has a won deal), `worth_of_people`
  (person pages' paths: their largest open deal with an amount, newest of equals, the newest being
  on the company page written last (in USD when any is, else within the newest deal's currency:
  amounts never compared across currencies), as a `Worth`: its `deal_id` the deal's key
  `companies/<slug>.md#<deal name>`, amount in its own currency, book, basis, `how` in one sentence
  and the `source` it was read from: its source note's first line, dated by the note's commit, else
  "your CRM" for a deal linked to one), `worth_of_deal(key)` (an old `d_…` id finds none) and
  `people_reached` (the person pages behind addresses and phones, a phone also by its last ten
  digits); never a
  figure without a deal. `store.card_worth` keeps a card's worth as it was proposed, and the
  user's own figure beside it (`said_by` `rep`, migration
  `202610132230_card_worth_takes_the_reps_figure.sql`), which replaces Atlas's wherever a card's
  worth is read (`shown`).
  `store.month_worth` counts a month (the user's calendar month, in the zone the caller gives):
  `went_out` sums the kept worth of cards that went out in it (status `sent`, `decided_at` in the
  month; the user's own figure where they gave one), each deal once at the amount and book of its
  newest such card (a user's figure on a card with no deal counts on its own), one `Figure` per book
  and currency (never added across currencies); with `routine_id`, only the cards that routine's
  runs proposed (in a run's session or a task delegated under it, or bound to one through
  `action_reviews` or `requested_actions`). `answers` counts the cards that went in it with no
  Grow or Save figure, the cards whose tag reads Answer (`month_worth.ANSWERED`, over What Atlas
  did's decided cards, `month_worth.DECIDED`); a chat reply is none (the user, 2026-11-06).
  The Trail (What Atlas did) is read from the store by `store.trail` (answers, routine runs,
  briefs, published files), `store.trail_cards` (decided cards, worded from their payload, the
  people they reached by the name on their Rolodex page, on whose say-so: the user's click or
  spoken yes, a routine, or for a card nobody decided what `store.requested_actions` kept let it
  go, a rule's sentence, the account's Always allow, Auto Review or the user's request (what Auto
  Review let go in the user's own chat or Compose press reads as their request, since the
  reviewer lets through what the user asked for; Auto Review is named for Atlas's own work and a
  routine's; `store.trail_reviewed` likewise, through the root task's session, though its receipts
  are never `went_without_card`); such a
  card that went is `went_without_card`, one of Home's Results; one that Atlas's own work later
  made again, unsent, says `Atlas didn't send it again later.` from `store.sends_not_made_again`) and `store.trail_rolodex` (the Rolodex's
  readings per day and outcome, from `rolodex_readings` and their tasks, and the people's pages
  Atlas's changes updated, from the folder's History); `store.trail_seen` keeps the rows the user
  has seen. None of them reads the old Rolodex tables.
  Side calls outside any run (offer replies, page suggestions, write-up parts) reach the model
  through the engine's one `SideModel` (`Accounts.side_model`: the configured model at the
  `rolodex` effort, on the transport holding the profile's database, so a call takes the user's
  own model key) and ask for strict JSON read back as data through `atlas.strict_json`
  (`strict_object`, `parsed`, values on one line, `is_date` days the calendar has, `quote_in`). A
  change the user asked for to their CRM (`EditCrmRecord`: only within the authenticated request)
  is read back and kept on its page at once by `approvals/crm_changes.py` through
  `rolodex_people` (`link_crm`; a deal's `update_deal`: its CRM stage label, its stage forward
  along the ladder or to a close, amount, close date and next step); a page that can't be
  written is left to the next reading. Every change moves the folder's newest commit
  (`rolodex_pages.head`), which is how `atlas serve` notices changes another process made.

## Reliable newest-first reading (2026-10-19, retired)

Retired 2026-10-23 with the move to Rolodex pages: the old Rolodex's mail, calendar and CRM
reading and the LLM wiki's document reading that
`docs/adr/2026-10-19-reading-uses-one-newest-first-flow.md` describes are gone. A Rolodex reading
is a run of Atlas's own that reads newest first with its own tools (`api.rolodex_reading`).
`atlas.reading_settings` now holds only `RolodexSettings`.

## Evidence-backed saving (2026-10-19, retired)

Retired 2026-10-23 with the move to Rolodex pages (`docs/adr/2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`). The nightly reading files what Atlas learns about people, companies, deals and commitments into pages; during the day a run writes a page, with the page tools, only for what changes what Atlas may do or what the user asks to change. There is no save queue, `knowledge.save` job, read-time evidence capture or `knowledge_sources` handle;
their tables stay until the old Rolodex and wiki tables are dropped.
