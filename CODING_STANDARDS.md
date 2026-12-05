# Coding standards

Read before writing code. The `review` skill checks every change against this file.

## Code

- **Names and structure carry the meaning.** Comments are rare and say only what code can't:
  - the file's first line: what the file owns (a module docstring in Python, a `//` line
    elsewhere);
  - on a module's public entry points: the contract a caller can't read from the types
    (invariants, ordering, error modes), in a short docstring;
  - a one-line *why* where the code would surprise a reader (an external constraint, a stopgap).
    History and old code live in git.
- Names use the words in `GLOSSARY.md`: functions, files, variables, UI copy.
- Files up to 800 lines, Python functions up to 100 (`scripts/check_changes.py`; a TypeScript
  function's length isn't checked), a guide (`AGENTS.md`) 10,000 words.
- A file holding only its first line is a planned module; build it test-first against that line.
- **Migrations expand, then contract.** The release before must still run on a migrated
  database, or rolling back means restoring a copy and losing what users wrote since. So a
  migration adds (a table, a column, a CHECK value; a rebuild that keeps every column) in one
  release, and drops or renames what older code reads only in a later one, once no kept release
  reads it. The copy a deploy takes before migrating
  (`docs/adr/2026-10-25-a-deploy-copies-each-database-before-migrating.md`) is the safety net, not
  the plan.

## Design

- **Fix the first wrong step, not where it showed.** Trace a failure back to the first place the
  code did something it shouldn't, and fix it there. A guard is a fix only when the state it
  handles is one the system may really be in; otherwise find what produced that state. Fix every
  place with the same fault, not just the one reported.
- **Model the domain in data.** A state machine, a typed model or a lookup table instead of
  booleans that must stay in sync or an `if` chain that grows by one branch per feature. Read a
  stored lifecycle's named groups, never a copied list of its states
  (`docs/adr/2026-11-10-every-lifecycle-is-declared-once.md`).
- **Running twice ends the same as running once.** A step that can run again after a retry, a
  restart or a deploy (a task step, a routine, an app notice, a migration) reads the state that
  exists and applies only what is missing. Whatever a crashed run leaves behind (a lock, a
  claimed job, a half-written file) is something the next run can recognise as stale.
- **Separate shared state before locking it.** When two workers might write one file, row or
  key, first give each its own and combine them where they're read. Lock only when one shared
  writer is a real rule.
- **Tests check what callers can see.** A test fails when the behaviour breaks and keeps passing
  when only the internals change: assert return values, errors, stored state and outside effects
  (the request sent, the card shown), never private helpers or call order. Take the expected
  value from the requirement, not from a run of the code.

## Definition of done

A change is done when every item holds, in the same PR as the code:

1. **Tested first.** A test that failed before the change passes after it.
2. **Driven in the real app.** A change's own tests share its builder's assumptions, so they can
   pass while the user still gets the wrong result. Drive the user's own path to the behaviour
   with the `verify-atlas` skill, each case the spec or issue names, and confirm the result on
   screen and in the engine (`rpc` reads, stored state).
   - Behaviour that rests on the model's judgment runs on the live model, its key exported. A
     scripted fixture proves the wiring only, and the evidence says so.
   - Anything wrong found while driving is a bug: fix it test-first (item 1) and drive again.
   - The PR description lists the run id, each case driven and its evidence (screenshots,
     `rpc` output), and each case not driven with what it waits on (a person at the
     microphone or Touch ID, a real account, the cloud computer, a deploy).
   - When the skill can't reach the feature, extend its map in the same PR
     (`maintain-verification-skill`).
3. **Green after rebase.** Rebased on `origin/main`, then CI passes on the PR. When the pre-push
   hook's `scripts/check changed` fails, fix the failure rather than skip the hook; `scripts/check
   desktop` or `cloud-computer` still runs by hand when that part changed. A test that passes
   when run again alone goes in `docs/flaky-tests.md`. The whole suite is CI's: one machine often
   runs several worktrees' suites at once, where a full run is slow and its timing-sensitive
   tests fail under the load. Run all of `scripts/check` locally when CI can't run.
4. **Docs match the code.** Every doc that describes the changed behaviour says the new thing:
   the file's first line, `docs/specs/`, `README.md`. A guide (`AGENTS.md`) keeps rules that need
   judgment and moves other words out: a checkable rule to its check and a line citing it, a
   topic's detail to a file its map names in `docs/guides/<area>/`. Delete a line only when a
   check or the code already says it.
5. **Words defined.** A new project term is in `GLOSSARY.md`.
6. **Decisions recorded.** A choice that is hard to reverse, surprising without context, and a
   real trade-off gets an ADR (format: the `domain-modeling` skill).
7. **Borrowed code credited.** Anything copied from another project is listed in
   `THIRD_PARTY_NOTICES.md`.
