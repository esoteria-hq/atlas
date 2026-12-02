# Forget everything is declared by the stores, and every table has a fate

Forget everything was one RPC handler that knew which tables hold the user's words and in what
order they go, with a paragraph of prose beside it. A store that gained the user's words had to
be remembered there, and often wasn't: at least 7 of the 20 commits to that handler before this
one were catch-ups, and `2026-10-31-forget-everything-takes-atlass-wake-ups.md` opens with one.
No test listed the tables, so a migration adding a table of the user's words passed CI.

Now each store declares its own step next to the SQL it runs (`FORGETTING`: a `Step` in a
`Phase`, or the `Sessions` it holds), and `store.forget_everything` runs them, phase by phase. The
one thing a step can't do in the store, stop running work, goes through a port (`Stopping`), which
the API adapts and the store tests fake. Every table in the migrated schema has a fate in one
ledger (`store/forget_everything_tables.py`): forgotten by a named step, thinned, scrubbed, gone
with the row it hangs from, kept with a reason, or holding no one's words. A coverage test reads
`sqlite_master` and fails on a table without one, at the migration that adds it.

Writing the ledger found six tables of the user's words that Forget everything missed, each now
fixed: Dictate takes, secret requests and teaching demonstrations whose chat went, the dismissal
records of cards that went, the retired routine proposals, and handled Linear deliveries'
payloads.

## Considered options

- **Each store module declares its own tables' fates.** Rejected: a table's writers are not one
  module. 59 of the 350 tables are written by two or more (`execution_cards` by 15), 84 by none
  (retired tables, FTS shadows), and some from outside the store. One ledger is also the one page
  to audit for privacy. The steps, which are code, stay with their stores, and the ledger names
  them (`Forgotten(by="open items")`), which the coverage test checks.
- **Order by a graph of "runs after" between steps.** Rejected: five phases say every order that
  matters (before the sessions, the sessions, after them, the last of the words, after every
  run), and within a phase steps run in the registry's order. The one order inside a phase that
  matters, the Rolodex's carry-over before its folder and tables, is one step.
- **Find the tables of the user's words by scanning a full engine's tables for a phrase** (as the
  end-to-end tests do with `tests/api/table_scan.rows_holding`). Kept for those tests, but it only
  finds a table some test writes the phrase into. The ledger covers every table, written or not.
