# A computerUse Subagent drives its parent task's browser

A computerUse Subagent's commands and files name the task that started it, as that task stands now
(`task_asker`), not the Subagent's own task; its browser requests and the Screen its sign-in hands
the user name `tasks.browser_owner` (that parent task, or the earlier chat message whose Chrome it
carries on in: `docs/adr/2026-12-07-a-chats-next-message-carries-on-in-its-chrome.md`). They are
asked in that task's session, so the chat's orb hears waking, the page, Take over and Hand back. Only one computerUse Subagent works in a
task's browser at a time; a second start is refused with the running one's id, since two would
share one browser and one Screen. Before this, every task, Subagents included, got its own
Chrome with an empty profile and its own display, so a Subagent started signed out of every site
the chat had signed in to, and on the default cloud computer (two browsers on a `t3.medium`) a
third browsing task waited two minutes and failed.

## Considered options

- **A browser of its own per Subagent (the 2026-10-10 ADR's per-task browsers).** Rejected: an
  empty profile, a slot of the machine's two, and a Screen the user hasn't seen.
- **Shared sign-ins copied into each task's browser.** That is PR #170's work for every task; it
  doesn't stop a chat and its Subagent taking two of the two slots, and Take over would still show
  a browser the user didn't watch.

## Consequences

The parent can't drive the browser while its computerUse Subagent does; the main agent doesn't
drive it anyway (`docs/adr/2026-10-30-atlas-coordinates-and-delegates-past-two-rounds.md`). The
Subagent's requests claim the parent's current execution, so a parent woken while it works doesn't
fence it out. Its commands run in the parent's task folder, so files move between them without a
share. A computerUse Subagent of another task still gets that task's browser, so two chats still
take two browsers; two messages of one chat share one browser on both Atlas's Chrome and a cloud
computer (`docs/adr/2026-12-07-a-chats-next-message-carries-on-in-its-chrome.md`).
