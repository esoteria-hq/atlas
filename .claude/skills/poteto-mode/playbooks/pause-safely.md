# Pause safely

**You own a clean stop: a checkpoint a cold agent can resume from.** Only on an explicit pause.
"Keep going", "going to bed, keep going" or "don't stop" means don't pause.

1. **Stop at a safe boundary.** Finish the current step or back out of it. Start nothing new, and
   stop any subagents you started.
2. **Take no irreversible step to pause.** No PR and no push unless one was already out.
3. **Make the work durable** with one clear `wip:` commit on the current branch. Never `git stash`:
   the stash is shared by every worktree. If the tree is broken, say so in one line of the commit
   body.
4. **Write the resume note** with the `handoff` skill: the goal, what you were doing, what's done
   and proven, the current state, the next steps, the key files, and the gotchas. If a
   `show-me-your-work` log exists, point at it instead of repeating it.

**Reply:** where you are in the playbook, what's on disk (paths, not diffs), the commit you made
and whether the tree is clean, and the first action on resume. This is a pause, not a final
report.
