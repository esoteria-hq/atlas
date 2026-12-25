# The profile database

The profile database: `connect()`, auto-vacuum and compaction, what of Atlas's finished work goes and when, transactions, migrations and rebuilds, declared lifecycles, chat display flags and message search. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

- Chat display flags (`private`, `sent`, `reaction`) are stored in the additive
  `messages.chat_display_metadata` column. Keep the older `display_metadata` JSON shape readable
  by the previous release. Chat search reads only the public conversation; model-history search
  retains its separate full transcript index.

- The profile database is `atlas.store.db.connect()`: WAL, foreign keys on, every migration
  applied, usable from any thread but one at a time. A new one is made with incremental
  auto-vacuum, so pages that deletes free go back to the disk (`db.give_back_free_pages`); one made
  before that is rebuilt with it once by `atlas compact`, its engine and worker stopped
  (`store/compaction.py`). Atlas's own finished work, a session it started itself, goes 30 days
  after it ended unless something still shown reads it, and its runs' starts after 7 days unless
  the run failed or was flagged (`store/finished_work.py`, `KEEPS_IT`, `START_KEEP_DAYS`, `MARKS_KEEPING_THE_START`;
  every column naming a session, task or run is listed there as keeping it or going with it, and
  a new one must be; `docs/adr/2026-11-05-atlas-own-finished-work-goes-after-30-days.md`). Writes that must land together go in
  `with transaction(connection):`, which nests and never spans an `await` (main's `takes.save`
  uses `with connection:`). Schema changes are new files in `atlas/store/migrations/`
  (`YYYYMMDDHHMM_slug.sql`, no transaction BEGIN or COMMIT inside), applied by `connect()` and by
  `atlas migrate`, each in its own transaction unless adjacent files are declared an atomic batch in
  `atlas/store/migrations/batches.json`. Transactions run with foreign keys off, so one may rebuild a table
  others refer to (SQLite changes a CHECK only so) without their rows cascading away; before it
  commits every row must still name a row that exists (`PRAGMA foreign_key_check`), or it fails.
  A rebuild keeps every column and CHECK value the migrations named before it gave the table,
  whichever branch wrote them (`usage`'s tasks, `approvals`' kinds, `connections`' providers;
  `tests/store/test_usage.py`, `test_approvals.py` and `test_connections.py` check the last rebuild
  against the code's `Task`, `CardKind` (`atlas.card_kinds`) and `PROVIDER_NAMES`, which names all nine finance
  providers since `202610121200_connections_take_finance_providers.sql`). Never edit a migration
  that has been merged. Migrations expand, then contract: the release before
  must still run on the migrated database.

- Nine tables (cards, approvals, routine runs, tasks and their steps; the list is in
  `202612251500_page_table_changes.sql`) count their own changes by their `page_*` triggers, so an
  open page needn't read them again after every commit. A migration that rebuilds one makes its
  three triggers again; one that rebuilds `execution_cards`, `execution_followups` or `routine_runs`
  first drops the `page_*` triggers on `tasks`, `task_steps` and `task_todos`, which read them, and
  makes those again too (`tests/api/test_page_stamps.py` fails without them).
- A state column's lifecycle (its states, the moves between them, the named groups readers use)
  is declared once in `store/lifecycles.py` and written through its `move`, which refuses an
  undeclared move and fences on the row's current state; `tests/store/test_lifecycles.py` holds
  each declaration to its CHECK and Literals and fails a CHECKed `status`/`state` column with no
  declaration (`docs/adr/2026-11-10-every-lifecycle-is-declared-once.md`). A column that holds
  NULL for one state (a run's `ending` while it goes) names that state `unset`. A topic may have
  its own sibling (`store/*_lifecycles.py`), listed in the same `DECLARED`.

- `messages_fts` (FTS5) indexes message content, tool names and tool calls, tool output only in
  its first 8,192 characters, and the title of the message's chat; triggers keep it in step,
  cascaded deletes and a chat's new title or rename included. The model's `SearchPastChats`
  (`store/session_search.matching_messages`) so finds a message by what its chat is about, lists
  a message holding every word before one found only with its title's help, leaves out by NOT
  only what a message's own words hold, never a chat by its title, shows a chat found only by its
  title by a message with words of its own before a bare tool call, and never shows the title as
  the snippet. `scripts/probe_past_chat_search.py` times it on 400,000 messages against an
  earlier commit's query and checks both list the same chats in the same order. The chat list's
  search reads its own index, `chat_messages_fts`, without titles. A migration that rebuilds `sessions` drops and makes again the view
  `messages_fts_src`, the three `messages_fts_*` triggers on `messages` and the two on `sessions`
  (`messages_fts_title`, `messages_fts_session_delete`): dropping the table drops those two
  silently, and without them a rename or delete corrupts the index
  (`tests/store/test_session_search_titles.py` fails). What the user sees, searches and lists
  (`SHOWN` in `store/sessions.py`) is active or compacted messages, never compression's summary
  rows (`summary = 1`).
  `atlas.store.search.match_words` turns the user's words into a query that never fails;
  `match_expression` does the same for the model's `SearchPastChats` query, keeping its capital
  OR, NOT and AND.
