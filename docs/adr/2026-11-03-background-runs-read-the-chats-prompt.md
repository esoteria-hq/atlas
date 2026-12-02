# Background runs read the chat's prompt, and SOUL.md is gone

Status: accepted (2026-11-03). Extended to Wake-ups by
[Wake-ups read the chat's prompt](2026-11-04-wake-ups-read-the-chats-prompt.md). Amends
[Background work reports to a Coordinator](2026-10-31-background-work-reports-to-a-coordinator.md)
and [Subagents come in Grok Bot's types](2026-10-30-subagents-come-in-grok-bots-types.md).

A routine's run, a brief's run and an Open item's check (the routineRun, brief and openItemCheck
Subagents) read the user's chat prompt, as Grok Bot's routine run reads its main prompt
(`buildSandAutomationSubagentSystemPrompt`, builder `ce1748b`): the chat's sections with the
three only a live chat needs left out (How a turn works, Files and visuals, Asking for
decisions), their own run section first after Who you are, and the chat's blocks, so USER.md,
MEMORY.md and the Rolodex's index are in front of every one of them. The Task helpers
(executor, knowledgeWork, computerUse, userComputerUse) keep their short prompt with no memory,
as Grok Bot's do (`memoryFactsInUserInfo` is false for them; executor and knowledgeWork look memory
up with RecallMemory). The Coordinator keeps its own short prompt, now with the Rolodex's index
and SearchRolodex and ReadRolodexFile to read past it.

No run reads a SOUL.md any more, and the engine no longer seeds one. Every run says who Atlas is
in the chat's words (`chat_sections.WHO_YOU_ARE`). A SOUL.md already in a profile is left on
disk, unread, and is no longer backed up.

Why: a routine's run read a helper's prompt, so it never saw the user's memory, the people they
deal with, Never fabricate data, the approval rules or the bar for what is worth telling them; a
routine drafting follow-ups could miss "never email the board". Grok Bot builds its routine runs
from its main prompt for the same reason, and Muse's scheduled workers have the curated memory in
front of them (a captured heartbeat knew the user's price floor before reading any file). SOUL.md
was read only by the runs still on the main instructions, the app had no way to edit it, and it
described a different character ("quiet, cool, minimal") from the chat's ("warm, concise"); how
the user wants Atlas to talk is a Preference in MEMORY.md, which every run now reads.

## Considered options

- **Send a routine's results back to the chat it was made in, as Grok Bot's main bot gets them.**
  Rejected: Atlas has many chats, like ChatGPT, and no one main conversation; the Coordinator
  stands in for Grok Bot's main bot and Muse's main agent.
- **The Coordinator on the chat's prompt too.** Rejected for now: it decides on reports and words
  cards rather than doing the work, and its sections already reuse the chat's words.
- **Memory in the Task helpers' prompts, as Muse's subagents inherit its context.** Rejected to
  match Grok Bot, whose helpers carry none.
- **Keep SOUL.md and read it in every run, as Muse does.** Rejected: nobody edits it, and one Who
  you are keeps Atlas sounding the same everywhere.
