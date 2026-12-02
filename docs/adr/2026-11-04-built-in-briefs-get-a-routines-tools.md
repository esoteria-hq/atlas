# Built-in briefs get a routine's tools

Status: accepted (2026-11-04).

The morning brief, the pre-meeting brief and the post-meeting brief run with a saved routine's
tools (`toolsets.TOOLSETS["brief"]`), the tools a morning brief the user saved as a routine would
have, as in Grok Bot, where every routine's run has the main agent's work tools. They used to run
with only the tools their skill's `sources` line named (calendar, mail, Slack, the Rolodex, sales
outcomes, the web, the transcript), checked and narrowed in `api.brief_execution`. The skill now
says what a brief reads; it no longer decides which tools the run gets.

A brief's run leaves out a routine's run controls (`PublishResultCard`, `UpdateRoutineProgress`),
since it ends with the brief itself, which Atlas saves as the brief's document, and keeps
`SetBriefCategory`. It can't ask the user anything, as a routine's run can't: it goes on with its
best guess or gets stuck. Its Brief run section carries Grok Bot's routine-run lines for what it
may raise and for email to anyone but the user, which waits on a draft card.

Why: the developer wants the built-in briefs to work exactly as a brief the user saved as a routine
works in Grok Bot. Grok Bot has no built-in briefs; it narrows tools by the kind of run, never by
a skill.

## Considered options

- **Keep the skill's sources as the run's tools.** Rejected: it is Atlas's own rule, not Grok
  Bot's, and a brief couldn't look further when a source pointed elsewhere.
- **Also give a brief `PublishResultCard`.** Rejected: a brief would have two ways to deliver,
  and the brief already reaches the user through its card, which the Coordinator decides on.

## Consequences

A brief can do what a routine's run can: sends and changes go through Auto Review and their cards
as a routine's do, and the skills still tell a brief to read and draft, never send. A write-up run
drafts its follow-up to a card once per meeting (`skills/meeting-write-up`). Its task then waits
on that card, so a brief is published as soon as its run has written it, finished or waiting only
on a card it raised (`store.briefs.publish`): the follow-up's card never holds back the write-up.
