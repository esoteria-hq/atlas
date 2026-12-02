# Wake-ups read the chat's prompt

Status: accepted (2026-11-04). Amends
[Background work reports to a Coordinator](2026-10-31-background-work-reports-to-a-coordinator.md)
and [Background runs read the chat's prompt](2026-11-03-background-runs-read-the-chats-prompt.md).
Amended by [Jev's wake starts a Wake-up directly](2026-11-05-jevs-wake-starts-a-wake-up-directly.md):
the Coordinator no longer decides which changes become Wake-ups.

A Wake-up (trigger `event`, surface `wake`: Atlas looking into a change in the user's apps that no
routine owns, once the Decision model lets it through) reads the user's chat
prompt, as a routine's run, a brief's and an Open item's check do since 2026-11-03: the chat's
sections without the three only a live chat needs, then its own sections after Who you are (a
short Wake-up section saying nobody watches the run and what reaches the user is a card, the
seven steps of Looking into a change word for word, an item's live cards first, Work Atlas starts
on its own, and Bigger jobs and later checks), and the chat's blocks with memory and the
Rolodex's index. A Connection assessment is a Wake-up that can't ask; first discovery's batch
keeps the main instructions with its own role.

A Wake-up stays a run of its own, not a Subagent: it keeps the `wake_up` toolset (Open items,
cards, questions, Subagents), which a Subagent's manifest would cut down, and its cards go to the
user as they do today, not through the Coordinator. That part of the 2026-10-31 decision was never
built and is withdrawn; the Coordinator still decides which changes become Wake-ups.

Every run built on the chat's prompt that nobody watches is told only the keeping its tools can do:
what it learns of the user waits in Heard and no save is mentioned to a user who isn't there; a run
that changes no Rolodex page leaves notes; Where things go and Skills name only the tools it has.

Why: a Wake-up read the older main instructions, so it and the chat followed different words for
the same rules (memory, the Rolodex, Open items, what is worth a card), and it missed what the chat
gained since. Its abilities come from its tools and its own seven steps, which it keeps.

## Considered options

- **Make Wake-ups Subagents whose cards the Coordinator reviews (the 2026-10-31 text).** Rejected:
  a Subagent's manifest gives fewer tools, and a second review delays a card the Wake-up's own bar
  already weighed.
- **Keep the main instructions for Wake-ups.** Rejected: two prompts saying the same rules in
  different words drift apart.
