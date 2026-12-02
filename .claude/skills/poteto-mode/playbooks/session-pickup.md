# Session pickup

**You own the resume point. Read the prior trail; don't redo it.**

1. **Find the prior trail**: a handoff document (the `handoff` skill's), a `.full-send/<run>/`
   folder or a `show-me-your-work` log, a pushed branch or PR, or a Claude Code transcript. A
   transcript lives at `~/.claude/projects/<slug>/<session>.jsonl`, where `<slug>` is the
   workspace path with each `/` and `.` turned into `-`; read only this workspace's folder. Read
   the last messages first, then scan back for the decisions. Parse a long transcript in a
   subagent and keep only the reduced timeline here (**guard-the-context-window**).
2. **Rebuild the working state**: the branch and worktree, what already landed (`git log`, `git
   diff` against the base), the open todos, the decisions made. The trail is authoritative; don't
   re-derive it.
3. **Compare done with pending** and name the resume point. Don't re-run the prior reproduction or
   redo finished work.
4. **Route the rest** to the playbook it fits, and say what you're doing with the prior work:
   continuing it, finishing a recommendation, confirming or overturning a conclusion, or
   explaining why a run failed. That playbook owns everything after.
5. **Check the inherited claims** against the goal on the real thing (**prove-it-works**). A
   prior "it passed" is not the proof.

**Reply:** where the prior session stopped, what you inherited and what you redid (ideally
nothing), the resume point, and the outcome.
