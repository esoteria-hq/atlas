# SQL text is built from code, and every value is bound

Status: accepted (2026-12-08).

Bandit's check for SQL built from strings (B608) raises 517 warnings across `atlas/` (`uv run
--with bandit bandit -r atlas -t B608`). Each is a query whose text Atlas puts together with an
f-string, `+` or `.format`. None inserts a value from a request, the model, an email, a provider or
a file the user chose: every value goes to SQLite as a bound `?` parameter. This page is the
answer a security review gets for all 517; it was checked site by site on 2026-12-08.

## What goes into the text

Most sites insert one of two things, which a script sorted by reading each site's syntax tree:

- **A module constant**: a column list, a `SELECT … FROM` head, a table name (277 sites).
- **A list of `?` marks** sized to the values bound beside it, such as
  `",".join("?" * len(ids))` (116 sites).

The other 255 inserted expressions were traced by hand to where their text comes from:

- **220 are fixed in code**: a literal, a choice between literals (`DESC` or `ASC`), or a helper
  whose output is built only from those. The common helpers:
  - `Lifecycle.sql(group)` (`atlas/store/lifecycle.py`) writes a state group of a table declared
    in code as `('a','b')`; an unknown group raises.
  - `Lifecycle.move(sets=…, where=…)` takes column names and a condition from its callers; all 53
    pass literals, and the values are bound.
  - `card_liveness.where`, `approvals.proposed_by`, `comebacks.passed_over`,
    `routine_states.run_fence_sql` and the like take a table alias, which every caller writes as
    a literal (`'t.id'`).
  - A few read names from the database's own schema (`PRAGMA table_info`, `sqlite_master`), which
    only Atlas's shipped migrations create. The migrations themselves are `.sql` files in the
    package (`atlas/store/db.py`).
- **12 are more `?` lists**, built in a local first.
- **2 are numbers from code or the clock**: the ranks 1 to 3 from a constant
  (`atlas/store/sessions.py`) and the time a migration ran (`atlas/store/db.py`).
- **21 are not SQLite**: Salesforce SOQL (`atlas/integrations/salesforce*.py`) and QuickBooks'
  query language (`atlas/integrations/quickbooks_actions.py`). Those APIs take no bound
  parameters, so each value is written as a quoted literal through `soql_text` or `quoted`, which
  escape `\` and `'`; numbers pass through `int()`, and object names must be in a table in code.

## Why no rule enforces it

Ruff's S608 is the same check as B608: turning it on means a reasoned `noqa` on 517 lines, and a
new site would only need one more. A rule that the inserted text is fixed would have to follow
locals and helper arguments to their callers, which is the hand trace above. Review keeps it
instead.

The weak point a reviewer should know: about 20 helpers take SQL text as a plain `str` argument
(`Lifecycle.move`'s `where`, the alias helpers, `demonstrations.create(**fields)`'s keyword
names). Each is safe because every caller passes code text; nothing in the types stops a new
caller from passing a value. A change that passes anything else to one of them is a defect.
