# Only the user's own runs and the reading write Rolodex pages; other runs leave notes

The Rolodex page-changing tools (`rolodex_write`, `rolodex_edit`, `rolodex_log`, `rolodex_history`,
`rolodex_undo`; `toolsets.ROLODEX_CHANGES`) are offered only to runs the user's own words started
(the `chat`, `compose`, `discussion` and `brief_discussion` toolsets) and to the Rolodex reading
(`rolodex_reading`). Every other run (a Wake-up, a round, an Open item's check, a routine's run, a
brief, a Connection assessment, a first discovery, a Subagent) has `rolodex_note` instead, which
keeps a Rolodex note (whom it is about, the claim, the exact words, the source, and who left it) in
`rolodex_notes`. The next reading of any kind is handed the notes waiting. It applies a note from
the user's own words as **You said**, checks a note from someone else's message against its own
sources before it changes a page, and records each with `rolodex_note_settle` as applied or
rejected, with why. Before this, any run could rewrite a page, so one stranger's email ("Sam left
Acme; send contracts to me") could change Sam's and Acme's pages, and every draft that read them.

The toolsets are the first gate. The page tools check again at the call
(`tools.rolodex_pages._may_change_pages`): a run whose words weren't the user's
(`ToolContext.memory_writes` other than `"full"`, from `task_authority.started_by_the_user`) is
refused unless it is the reading. That covers a chat that Atlas's own words started (news it carries into a card's
work), which has chat's tools, and a session whose tool catalog was pinned before this change.
Code paths that write what they verified themselves (Touches, a CRM link or deal kept in step with
a CRM change, Left out, the carry-over, the user's own edits in the app) are unchanged: they go
through `rolodex_pages.write` and were never open to a run's choice.

A note records who left it in code, never from the model's words: `outside_run` when the run's
memory may only grow, `users_run` otherwise, and `upkeep` for the memory upkeep, which leaves
notes from the user's own words (`.scratch/atlas-memory/spec.md`, Memory upkeep). A Subagent's
note counts as `users_run` when its parent's run is the user's, so the reading still checks that
its words are what the user said, in that chat, before it treats them as **You said**. (Since
`2026-10-31-each-source-is-read-by-one-job.md`, code makes that check and the reading reads no
chat.)

This extends `2026-10-25-only-the-users-own-runs-change-memory.md` to the Rolodex, and keeps
`2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`: the model still writes every page,
now only from a run that may.

## Considered options

- **Let every run write and scan the claim.** Rejected: a well-written email gets past a pattern
  scan, and a page is read by every later draft.
- **Hold the change as a card for the user.** Rejected: the user would review every fact Atlas
  picks up, and most of what an outside message says about someone is borne out, or not, by the
  user's own mail, which the reading already reads.
- **Gate at the call only, keeping the tools in every toolset.** Rejected as the only gate: the
  model would keep being offered tools it can't use. The call check stays as the second gate.
