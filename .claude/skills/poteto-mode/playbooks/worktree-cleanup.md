# Worktree cleanup

**You own a clean list; the developer owns every removal.** This is the one playbook that deletes,
with no review to catch a slip, so the gates below are the review.

1. **Snapshot and audit.** Record `df -h /`, then run
   `.claude/skills/poteto-mode/scripts/worktree-audit.sh` (**build-the-lever**). It reads the paths
   from `git worktree list` (T3 Code's, Claude Code's and any other), never typed by hand, and
   lists each worktree's size, age, merge state, uncommitted work, push and PR state, the last
   Claude Code session started in it, and a suggested bucket. It deletes nothing.
2. **The bucket is advice, not permission.** Threads still open in T3 Code or Claude Code are the
   real signal (**prove-it-works**). Get that set from the developer, or from T3 Code's worktree
   list when its tools are loaded, and check every candidate against it: an open thread wins over
   `likely-done`. Sessions from other tools (Codex, Cursor) don't show in the audit.
3. **Check use before proposing.** For each `check-recent-session` row, or any you doubt, have
   subagents read that session's transcript (`~/.claude/projects/<slug>/`) and report whether it
   is still going and which worktrees it uses (**guard-the-context-window**). A session can run
   subagents in other worktrees whose names never appear in the sidebar; those are in use too.
4. **Ask before removing anything.** Put the exact list of paths in one `AskUserQuestion`, each
   with its size and why it looks done. `wip:N` means N tracked files with uncommitted changes:
   show the diff, because that work is gone once removed. `scratch:N` means untracked files only:
   name them. A clean worktree's commits live on in its branch. `hold-locked`, `hold-wip` and
   `hold-open-pr` rows stay unless the developer names them.
5. **Remove only the approved paths:** `git worktree remove <path>` for each, `--force` only for a
   path the developer approved with its scratch files, then `git worktree prune`. Branches stay,
   so no commit is lost. Confirm with `df -h /` and the audit again.

Never delete anything else to make room: Docker containers or images, caches, other sessions'
files. When the disk is still short, say how much is left and stop.

**Reply:** `df -h /` before and after with the space freed, the worktrees removed, and one line
for each one kept (open in which thread, or uncommitted work).
