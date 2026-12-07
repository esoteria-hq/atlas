---
name: no-comments
description: Send Comment Sicko over a branch's changes to strip comments the code should carry, fix what it flags, and offer to enforce claimed constraints in code.
disable-model-invocation: true
---

# No comments

Spawn Comment Sicko, then act on the findings you accept. Its fresh read outranks yours: you wrote
these comments, it didn't.

## Scope

The files or diff the caller names. Otherwise the branch's changes against `main`: run
`git merge-base origin/main HEAD`, then `git diff <sha>` with the sha it printed.

First run `git status --porcelain`. If it prints anything, stop: tell the developer to commit their
work and run it again. Never commit, stash or restore their work for them. On a clean tree Comment
Sicko's edits are the only uncommitted diff, so reverting one can't touch anything else.

## Steps

1. Spawn one subagent with `subagent_type: "comment-sicko"` and the scope. Don't restate its
   rules.
2. Read its report and `git diff`. Reject, and revert in Comment Sicko's files only (`git restore
   <file>` when every edit in the file is rejected, by hand otherwise; never `git restore .`):
   - any edit to code that isn't a comment, or to a file outside the scope;
   - a deleted comment that its brief's keep list protects;
   - a `MUST KILL` whose reason is wrong, or that condemns code kept on purpose.

   A `MUST KILL` on a surprise in our own code stays actionable, and its comment stays deleted
   unless it names its record. A kept comment survives only with proof that it is about something
   we can't change, or that the ADR or spec it names is tracked by git (`git ls-files`), or the
   issue or pull request it names is this repo's. A `.scratch/` note, a Linear id or a spec's code
   is no record. Look for suppressions in scope it missed: one hiding a correctness or safety rule
   gets its symbol flagged `MUST KILL`, and stays when it is in this repo's form.
   Before accepting a kill or a keep that rests on a bare `IMPORTANT` or `do not remove`, trace the
   symbol or read `.claude/skills/why/SKILL.md` and follow it on it. An unclear kill stays deleted; a keep that is refuted or
   still unclear is deleted. Reject a bad report once: revert its files with `git restore` and rerun
   with its fault named. A second bad report ends the run, reported open.
3. Fix the small accepted flags directly: delete the dead path, drop the parameter, call the real
   API. When any fix needs a new shape, read `.claude/skills/architect/SKILL.md` and follow it once over the accepted set and
   the code around it, and stop at its sketch; step 4 builds it.
4. Build the smallest fix of the root cause inside the scope, and remove every workaround a flag
   names. When the root cause is outside the scope, land the smallest fix inside it and report the
   rest open. The **principle-fix-root-causes** and **principle-redesign-from-first-principles**
   skills guide the intent; neither widens the scope.
   A guard on the symptom is never the fix.
5. A **constraint comment** says `do not remove`, `do not change wording` or `ask X before
   changing`. Keep one about something we can't change, or one that names its record. For the rest, offer the cheapest way to
   enforce it inside the scope: a type, a runtime check, a test, or a rule in
   `scripts/check_changes.py`. Wait for the developer's yes; with nobody watching (`full-send`),
   enforce only what the caller approved up front. Approved: enforce it, then delete the comment.
   Otherwise: delete it, report the constraint as unenforced, and sketch the work outside scope.
6. Report the deletions (count), comments restored, reruns, the architect sketch, the fixes, the
   enforcement offers and what was enforced, constraints left unenforced, and other open work.
