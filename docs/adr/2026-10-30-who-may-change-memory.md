# Who may change memory: the user's own words go in, other people's wait in Heard

Only the user's own words change USER.md and MEMORY.md. A run the user's own words started (their
chat or Compose request, their discussion of a card) saves straight to the files, with full add,
replace and remove (since PR #186, UpdateMemory's write and forget, a correction being a forget
and a write). The memory upkeep (`atlas/harness/memory_upkeep.py`, which replaced the
memory review) changes memory only from the user's own words: what they
said to Atlas, or wrote themselves in mail or Slack scoped "always". To keep the files within
their limits it may also merge duplicates, retire superseded lines and move lines to Archived
memory, each logged and undoable. Everything learned from other people's words goes to Heard, not
yet kept. A run someone else's message started (a Wake-up, a round, a routine's run, an
Outside-woken run, news Atlas carries into a chat) never writes either file. Its memory saves
become daily-file learnings with the status `heard`, learned from the message the run began with
(chosen by code) and naming who wrote it when the change says. Each quotes the other person's own
words the save names, which code accepts only when they are in a value of what the run read of
their message (the email as the change's first look, fresh read or a tool's result held it), at
least two words, never Atlas's own account of the change or an id. Its replace and remove are
refused. What Atlas knows lists these lines with Keep and Dismiss. Keep is
the user's word: the line goes into its file and section, its evidence still `by=heard` and
naming the sender ("heard from Dana in an email"), so another person's claim about the user's
wishes stays theirs. Dismiss takes it off the list. Both go in the memory log (`kept`,
`dismissed`).

Amended by `2026-10-31-a-full-memory-file-makes-room.md`: the upkeep no longer consolidates to make room; code moves lines to Archived memory when a save would overfill a file.

The add-only rule this replaces (`2026-10-25-only-the-users-own-runs-change-memory.md`) still let
one crafted email put a line into every later prompt, and a true fact from someone else got in
with nothing to show it was secondhand. Holding it in Heard costs the user a click for news they
want, and in exchange nobody else's words reach the prompt as memory until the user agrees. The
Keep is the click the earlier ADR turned down as a queue to work through. We take it now because
the daily files already hold each learning with its source, so a waiting line costs nothing to keep
and the page can show where it came from.

Supersedes `2026-10-25-only-the-users-own-runs-change-memory.md`.

## Considered options

- **Keep add-only.** Rejected: a planted line still reaches every prompt until the user notices
  and forgets it.
- **Let the model name who said it.** Rejected: the code takes the sender from the change's
  observation, as it takes the source message, so a run can't misattribute what it heard.
- **Quote the message the run began with.** Rejected: for a Wake-up that message is Atlas's own
  notice of the change (what changed, its account and ids), so the user would judge a claim with
  none of the sender's words in front of them.
- **A new learning on Keep.** Rejected: the heard learning becomes `kept` and stays the line's
  evidence, so one claim keeps one id and Recently learned shows it once.
