# Every lifecycle is declared once

Status: accepted (2026-11-10).

A lifecycle (a task, a card, a routine, a connection) is written down once, as data, in
`atlas/store/lifecycles.py`: its table and state column, every state with the states it may move
to, and named groups of states that callers read instead of spelling the states out. The
mechanism is `atlas/store/lifecycle.py`. Its `move` changes a row's state only by a move the
declaration allows: it refuses an undeclared move as the caller's mistake (it raises), and it
writes `UPDATE … SET <column>=? … WHERE <key>=? AND <column> IN (<the states that may move
there>)` in the same statement, so a row that moved on meanwhile is left alone and the call
returns False. Tests hold each declaration to its column's CHECK in the migrated schema and to the
Literal types it names (the wire contract's among them), and fail a `status` or `state` column
with a CHECK that has no declaration, naming the file it goes in. Columns not yet declared are
listed in that test, a list that only shrinks.

Tasks are the first. Their states were read off the writers as they stand (about 70 `UPDATE tasks`
in some 35 files, each move noted beside it in the declaration), and about 65 copies of lists
like `('completed','failed','stopped')` became the declaration's groups, each keeping its members.
Writers that didn't look where the state stood now go through `move`. Start-up recovery's fail
turned a user's Stop into a failure that Try again brought back; a card left waiting on the user
could bring back work that had completed or been stopped; a budget refusal (the cloud computer's
hours, a research provider's units, a YouTube project's quota) left the run that met it still
owning the waiting task. A task's `finish` and `fail` move only from unfinished states (and a
stopped run's own end), so work that ends after the user's Stop stays stopped. A routine's state,
spread over `routines.enabled`, `routine_automation` and `routine_controls`, is written in one
place (`atlas/store/routine_states.py`), which also answers whether a routine's run is held. An
Atlas card's liveness (not shown, live, set aside, faded, dismissed) is one SQL expression and
named groups (`atlas/store/card_liveness.py`). At the engine's start, before any work, what the
last process left going is settled: runs with no ending end cancelled, model calls left going are
cut, and spending holds left reserved become uncertain.

Before this, each writer of a state column wrote its own `WHERE`, and each reader kept its own
list of which states count as ended. The lists disagreed, some writers checked nothing, and a new
state meant finding every copy. `CODING_STANDARDS.md` already asked for a state machine in data;
Atlas mailboxes, demonstrations and Forget everything's declared steps already worked this way.

## Considered options

- **A guard in each writer, as before.** Each one is right on the day it is written and drifts
  after; the three writers above are where it drifted.
- **A trigger in the database refusing undeclared moves.** It would catch every writer, but
  SQLite changes a trigger only by migration, a refused move fails the whole write rather than
  returning False, and the moves would live apart from the groups the code reads.
- **One module per lifecycle, beside its store.** Readers would import a store module to learn a
  group, and the check would have to find every declaration. One registry (`DECLARED`) is one
  place to read and one list the tests walk.

## Consequences

- A new state, move or group is added in `atlas/store/lifecycles.py`, or in a sibling module by
  topic (`campaign_lifecycles.py`, `chat_lifecycles.py`, `money_lifecycles.py`,
  `proactive_lifecycles.py`) whose declarations `DECLARED` lists; a migration that changes a
  state CHECK changes its declaration in the same commit, or the test fails.
- A declaration also names the states its rows start in and those they may rest in, where nothing
  Atlas owes a row a move (its work is over, or it waits only on the user or a new event); a row
  left long anywhere else is stuck. Every state is reached from a start and can reach a rest.
- A new state column with a CHECK is declared before it merges; the not-yet-declared list in
  `tests/store/test_lifecycles.py` may only shrink.
- Writers that already check the state in their own `WHERE` (claim, finish, requeue and others)
  move to `move` when next touched; until then the declaration notes each one.
- A column that holds NULL for one of its states (a run's `ending` while it goes) declares that
  state `unset`: `move` writes it and matches it as NULL, and the CHECK and Literals spell the
  other states.
- A task's finished states can still move on (Continue, Try again, a reopened chat), so tasks
  have no ended state; a lifecycle whose states really end shows them in `ended`.
- Rolling back to the previous release keeps working on a migrated database, but that release
  doesn't know `routine_stopped_by_its_run`: it holds the run that closed its own routine's Open
  item like any other run of the stopped routine, so that run loses Continue and Try again.
