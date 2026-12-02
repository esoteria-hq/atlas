# Coding standards

Read before writing code. The `review` skill checks every change against this file.

## Code

- **Names and structure carry the meaning.** Comments are rare and say only what code can't:
  - the file's first line: what the file owns (a module docstring in Python, a `//` line
    elsewhere);
  - on a module's public entry points: the contract a caller can't read from the types
    (invariants, ordering, error modes), in a short docstring;
  - a one-line *why* where the code would surprise a reader (an external constraint, a stopgap):
    fix the cause, or name the ADR, issue file or this repo's issue or pull request that says why
    it stays (`scripts/check_changes.py` checks an added excuse). History and old code live in git.
- Names use the words in `GLOSSARY.md`: functions, files, variables, UI copy.
- Functions up to 100 lines, files up to 800, a guide (`AGENTS.md`) 10,000 words: split code by
  topic into a sibling module, move a guide's words out (Definition of done, item 4).
  `scripts/check_changes.py` fails a change that makes one cross its limit or grow past it, and a
  new line that says "rep" instead of "user". <!-- allow-word: rep -->
- **A lint suppression names its rule and says why in a few words, on its line:**
  `# noqa: E402 - why`, `# pyright: ignore[reportPrivateUsage] - why`,
  `// eslint-disable-next-line no-console -- why`, and so does a rule turned down for a whole
  file (`/* eslint no-console: "off" -- why */`). `scripts/check_changes.py` fails an added one
  that doesn't, its message naming the form (`scripts/suppressions.py`).
- A file holding only its first line is a planned module; build it test-first against that line.
- **Migrations expand, then contract.** The release before must still run on a migrated
  database, or rolling back means restoring a copy and losing what users wrote since. So a
  migration adds (a table, a column, a CHECK value; a rebuild that keeps every column) in one
  release, and drops or renames what older code reads only in a later one, once no kept release
  reads it. The copy each deploy takes before migrating (`infra/server/README.md`, Deploying) is
  the safety net, not the plan.

## Design

- **Fix the first wrong step, not where it showed.** Trace a failure back to the first place the
  code did something it shouldn't, and fix it there. A guard is a fix only when the state it
  handles is one the system may really be in; otherwise find what produced that state. Fix every
  place with the same fault, not just the one reported.
- **Model the domain in data.** A state machine, a typed model or a lookup table instead of
  booleans that must stay in sync or an `if` chain that grows by one branch per feature. A stored
  lifecycle is declared once in `atlas/store/lifecycles.py`, or a sibling by topic
  (`*_lifecycles.py` beside it) listed in its `DECLARED`, and changed through its `move`; read its
  named groups, never a copied list of states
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

## Names that never collide

Several worktrees build in parallel, so nothing is numbered in sequence:

- **ADRs** live in `docs/adr/`, named `YYYY-MM-DD-slug.md`, and are referred to by file name.
- **Migrations** live in `atlas/store/migrations/`, named `YYYYMMDDHHMM_slug.sql`. Each applied
  file is recorded in `applied_migrations`, so a migration merged later with an earlier
  timestamp still runs.

`scripts/check` rejects a numbered name and any reference to an ADR that doesn't exist.

## Definition of done

A change is done when every item holds, in the same PR as the code:

1. **Tested first.** A test that failed before the change passes after it.
2. **Driven in the real app.** A change's own tests share its builder's assumptions, so they can
   pass while the user still gets the wrong result. Every change to what the user sees or what
   Atlas does (engine, desktop, prompts, tools) is driven with the `verify-atlas` skill before its
   PR is marked ready: the user's own path to the behaviour, each case the spec or issue names,
   with the result confirmed on screen and in the engine (`rpc` reads, stored state).
   - Behaviour that rests on the model's judgment runs on the live model, its key exported. A
     scripted fixture proves the wiring only, and the evidence says so.
   - Anything wrong found while driving is a bug: fix it test-first (item 1) and drive again.
   - The PR description lists the run id, each case driven and its evidence (screenshots,
     `rpc` output), and each case not driven with what it waits on (a person at the
     microphone or Touch ID, a real account, the cloud computer, a deploy).
   - A change to a screen (the app's renderer, the website) shows it under `## Before and
     after`: the screens on `main` and the same screens with the change, put in the repo with
     `verify-atlas publish`, and a recording only when pictures can't show it (an animation, a
     timing, a flow across several steps). A change that leaves every screen as it was says so
     in a line `Nothing to show: <why>`.
   - When the skill can't reach the feature, extend its map in the same PR
     (`maintain-verification-skill`).
   - CI's `evidence` check (`scripts/check_pr_evidence.py`) fails a PR that changes the engine,
     the desktop's app code, the cloud computer, bundled skills or `config/` unless its
     description names a run id or carries a line `Nothing to drive: <what it waits on>`. A new
     version of a coding agent (a lockfile in `cloud_computer/coding_agent/`, `claude_code/` or
     `codex/`) takes the run id of a real coding job; no reason stands in for it.

   Docs-only and CI-only changes have nothing to drive.
3. **Green after rebase.** Rebased on `origin/main`, then CI passes on the PR (a draft PR isn't
   checked; marking it ready runs CI). A commit's hook formats its staged files, stages what
   that changed, and lints them (`hk.pkl`). Before a push leaves the Mac, its hook runs
   `scripts/check changed`: CI's own plan for the branch's change (`ci_changes.push_plan`), so the
   change rules, the docs check, ruff, pyright, the module boundaries, the background-task check
   and the clock check on an engine change, the desktop's checks (`bun run checks`, as CI's desktop-static job runs
   them) on a desktop change, the changed test files (CI's, past 20), and the tests
   `scripts/affected_tests.py` names (those that mention words or names the change removed) when
   they are five files or fewer; it says what it leaves to CI. A failure stops the
   push; fix it rather than skip the hook. `scripts/check desktop` or `cloud-computer` still runs
   by hand when that part changed. A test that passes when run again alone goes in `docs/flaky-tests.md`. The whole
   suite is CI's: one machine often runs several worktrees' suites at once, where a full run is
   slow and its timing-sensitive tests fail under the load. Run all of `scripts/check` locally
   when CI can't run. The merge queue runs the whole suite on each PR combined with main and
   the PRs ahead of it, so PRs that pass alone and clash together fail there, and main takes that
   very commit; CI doesn't run it again on `main`.
4. **Docs match the code.** Every doc that describes the changed behaviour says the new thing:
   the file's first line, `docs/specs/`, `README.md`. A guide (`AGENTS.md`, 10,000 words at most)
   keeps rules that need judgment and moves other words out: a checkable rule to its check and a
   line citing it, a topic's detail to a file its map names in `docs/guides/<area>/` (10,000 words
   at most too). Delete a line only when a check or the code already says it.
5. **Words defined.** A new project term is in `GLOSSARY.md`.
6. **Decisions recorded.** A choice that is hard to reverse, surprising without context, and a
   real trade-off gets an ADR (format: the `domain-modeling` skill). Moving an enforced boundary
   always does.
7. **Borrowed code credited.** Anything copied from another project is listed in
   `THIRD_PARTY_NOTICES.md`.
