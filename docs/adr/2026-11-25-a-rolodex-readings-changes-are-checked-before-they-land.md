# A Rolodex reading's changes are checked before they land

Status: accepted (2026-11-25). ESO-519. Builds on
`docs/adr/2026-10-30-only-the-users-own-runs-and-the-reading-write-rolodex-pages.md`.

## Context

A reading writes straight into the Rolodex, so every claim it makes is on a page the user and
every chat read as soon as it is written. The reading runs on DeepSeek (`deepseek-flash`), and a
reading's claims can say more than its sources do: a date the email never gave, a title from the
wrong signature. The day's lint grades a sample after the fact; nothing checks a claim before
anyone reads it.

A prototype (branch `proto/held-reading`) settled the mechanism: a git worktree of the Rolodex per
reading, which the paths point at while the reading's own tools run, and its commits laid onto the
Rolodex one at a time when it ends. It also showed that a plain git merge or cherry-pick in the
Rolodex leaves conflict markers in a page a chat would read, and that a Forget breaks a worktree
and leaves forgotten words on disk.

## Decision

- **A reading writes into a held copy.** `api.rolodex_reading` makes the copy
  (`store.rolodex_held.hold`: a worktree on branch `held/<the reading's task>` with its own page
  index, the Rolodex's copied in) before the reading's task is ready. `registry.dispatch` runs each
  tool call of the reading and of its check inside `rolodex_held.held`, where
  `paths.rolodex_dir()` and `paths.rolodex_index()` name the copy (`paths.ROLODEX_HELD`). No
  caller changes, and a chat never sees a held change.
- **A separate check run confirms each claim.** When a reading ends, however it ends (stopped
  early or at its spending limit too), code starts a check run on its copy: toolset
  `rolodex_check`, surface `rolodex`, the same model, its message each changed page's diff. For
  every claim the reading added or changed, it opens the source note the claim cites, and the
  email or meeting when the note isn't enough. It keeps what the source says, corrects a figure,
  name or date, removes a claim no source supports or moves it onto the Uncertainties line, never
  adds a fact, and logs a `check` heading. It may edit and log, never undo, forget or delete, so
  no card ever holds a reading's changes back.
- **The copy lands when the check ends, however it ends.** `rolodex_held.apply` lays its commits
  onto the Rolodex one at a time through `rolodex_pages.write` (every guardrail checked again),
  keeping each one's `By`, `Users-Word`, `Ask` and `Reading`, under the Rolodex's lock
  throughout (now re-entrant, `store.rolodex_lock`), so no reader sees half of it. Per file it is
  a three-way merge from the file before that commit. A page changed in the same place meanwhile
  keeps the Rolodex's words, and its person goes back on the list to be read again. log.md and
  index.md keep both sides' lines. A commit a guardrail refuses goes a file at a time, so a person
  forgotten meanwhile is left out and the rest lands. Apply runs off the event loop. We measured
  about 27 ms a commit on the developer's Linux box, 60 commits in 1.6 s.
- **The check spends the reading's limit.** A reading may spend three quarters of what is left
  of its limit (`rolodex_readings.READING_SHARE`); its check is capped at what is left after it,
  counted on the reading's row (`check_task_id`, `check_spent_usd`). Without that share, a reading
  stopped at its limit would leave its check nothing. When the limit still can't pay for a
  check, the copy lands unchecked with a `check` heading saying why: work is never held for ever.
- **A reading that changed no page lands at once, with no check.** A copy that can't be read
  (its folder or branch gone) is dropped, and its people are read again by the next reading.
- **Forget and Forget everything drop every held copy first.** A reading still at work makes a
  fresh copy from the Rolodex as it is at its next call.
- **The next reading waits** until the last one's changes landed. So do its batch's settling
  and its `stopped` heading.

## Considered

- **A git merge or rebase of the held branch in the Rolodex**: a clash leaves conflict markers in
  files chats read, and a rebase rewrites what History shows.
- **Squashing the reading into one commit**: it would lose each change's `Users-Word` and `Ask`,
  which undo and Left out depend on.
- **Checking inside the reading's own run**: the same context that made a claim is the one asked
  to doubt it, and a reading stopped at its limit would never be checked.
- **A second model for the check**: every Rolodex job stays on the configured DeepSeek model.

## Consequences

- History keeps a removed claim: the reading's commit that added it, then the check's that took
  it out. No page ever shows it, but an undo of the check's change brings it back.
- A reading reads a quarter less in a day than before, for the same limit.
- Concurrent readings (one waiting on its delete's card) each hold their own copy and land in the
  order they end.
- When both sides add a line for the same page to index.md, the index can briefly hold two lines
  for it; the day's lint brings it back in step.
- A crash in the middle of applying leaves the copy, and the next start applies it again. A change
  already in the Rolodex is skipped, and only a log.md or index.md line changed meanwhile can come
  twice.
