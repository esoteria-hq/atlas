---
name: recall
description: Rebuild the developer's recent working context on a topic from Claude Code history, memory and the repo's record, and hand back a short current-state brief before starting or resuming work.
disable-model-invocation: true
---

# Recall

**Before you start or resume work, rebuild the developer's recent working context and hand back a
short brief of where things stand and what to do next.** Read only what the in-scope threads need,
then stop.

The context lives in two records. The developer's own history holds what was done and decided:
Claude Code transcripts at `~/.claude/projects/<slug>/<session>.jsonl` (`<slug>` is the workspace
path with each `/` and `.` turned into `-`; worktrees under `.claude/worktrees/` have their own
slugs) and the memory files in that project's `memory/` folder. The shared record holds what
happened around the same code under other names: PRs that shipped or were reverted, tickets and
specs in `.scratch/`, ADRs, and `docs/flaky-tests.md`. A feature with a long bug tail keeps most of
its story in the shared record, so don't rebuild it from transcripts alone.

1. **Route.** One specific earlier session to resume is poteto-mode's Session pickup playbook, not
   this. If the developer already gave a full state (paths, branch, the change), use it and skip
   the mining.
2. **Lock the scope.** Pin the window (default the last 7 days), the topic if named, and the
   workspaces (default this repo's main checkout and its worktrees; never another project's
   without being asked). State the scope back.
3. **Mine the history in parallel.** Spawn `Explore` subagents, each taking a slice of the
   transcripts. Tell each to order files by real modification time (`ls -t`), grep the topic
   first and read only the matching sessions and their relevant parts, and skip the current
   session and subagent transcripts. Each returns one block per session: topic, the developer's
   goal, decisions, open threads, corrections, and artifacts (PRs, tickets, branches), citing the
   session id. For one or two sessions, search directly. The raw transcripts stay in the
   subagents.
4. **Sweep the shared record** whenever the topic names a feature, file, area or bug. Read
   `.claude/skills/why/SKILL.md` and run its source control and written-record investigators alongside step 3, with the
   question turned from "why was this built this way" to "what's the current state, what's been
   tried and didn't hold, and what is still failing". Skip this only for pure activity recall
   ("what did I do this week").
5. **Check live state.** Take the PRs, branches and tickets found and check them with `git` and
   `gh`.
6. **Write the brief** to the contract below, grouped by thread, on the named topic only.

## Output contract

- **Capsule.** At most 5 bullets: what this work is and where it stands.
- **Threads.** One line each, with exactly one status tag: `[merged #N]`, `[open PR #N]`,
  `[in flight <branch>]`, `[verified, uncommitted]`, `[reverted #N]` or `[planned, not started]`.
- **Problems.** At most 5 recurring ones, including fixes that shipped and were reverted, so the
  next attempt starts where the last one failed.
- **Next move.** The single most useful next action, concrete.

Write it through the unslop skill (read `.claude/skills/unslop/SKILL.md` and follow it), citing history by session id and the shared record by its
source (PR #, ticket path, ADR).
