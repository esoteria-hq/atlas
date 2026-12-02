# Subagents come in Grok Bot's types

A Subagent now has a type, named as Grok Bot names its helpers: executor, knowledgeWork,
computerUse, userComputerUse, watchVideo and videoReview. The main agent starts one with
`Task` (first named `subagent_start`; a short title, a self-contained prompt and the type). Each type has its own
instructions, its own model setting and a manifest: the tools it gets and, for every tool it
lacks, the written reason (`atlas/tools/subagent_types.py`, enforced by a test over every
registered tool). An executor gets the work tools (shell, files, web, connectors, research and
the ordinary edits a request covers) but never the browser, sends, money, memory, routines,
skills or more Subagents. Only computerUse drives the browser, and only knowledgeWork loads
skills. This reverses two lines of `.scratch/background-subagents/spec.md`'s Out of Scope ("named
Subagent types with their own prompts" and "a different model for Subagents") and gives Subagents
no `routine` tool, which `.scratch/atlas-self-scheduling/issues/04` had given them. Before this,
every Subagent was the same generic worker. It had the main instructions with parts switched off,
the main model, and whatever tools the parent listed, so the browser, sign-ins and research all
landed in one prompt that served none of them well.

## Considered options

- **One generic Subagent, narrowed by a tool list the parent writes (Hermes's `delegate_task`,
  Atlas before this).** Rejected: the parent had to choose tools it couldn't see the effect of,
  and every Subagent carried prompt sections for work it wasn't doing.
- **Types with Atlas's own names (research, documents, computer).** Rejected by the developer:
  Grok Bot's names and their division of work are the model Atlas follows, and matching them
  keeps its prompts and tool lists comparable line by line (PR #166).

## Consequences

A Subagent's tools no longer depend on what the parent lists. A session stored with
`subagent_spawn` is offered `Task` in its place when its prompt is next rebuilt. Sends come back as drafts in the report rather than
through a withheld send tool. A tool added later must be placed in a group, or the manifest test
fails. Sign-ins from a Subagent come only through computerUse, the one type with the browser.
