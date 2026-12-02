# Website sends from computerUse go Grok Bot's way

Only a computerUse Subagent drives the browser now
(`docs/adr/2026-10-30-atlas-coordinates-and-delegates-past-two-rounds.md`), so a website send
(Send on a LinkedIn message, a form that submits to someone) is its to press. It presses one the
user explicitly asked for, once Auto Review lets it, as the main agent's did. Any other is let go
unpressed, as Grok Bot's computerUse "stops right before" it: the Subagent reports the exact send
with `Status: blocked`, Atlas asks the user in one plain question in chat, and on their yes resumes
the Subagent with their approval of exactly that send, which then goes. A button the floor keeps
(it pays, buys, deletes or changes access) still waits on its card, which shows in the user's
chat, the parent's, and Approve presses it in the parent's browser. The card stays bound to the
Subagent that proposed it (`action_reviews`); only the parked page's actions use the parent's
browser (`site_sends.browser_of`). This narrows
`docs/adr/2026-10-16-subagents-draft-and-atlas-sends.md` for website sends from computerUse alone:
before, every website send from the main agent parked its page and raised a card whenever Auto
Review didn't let it go at once.

## Considered options

- **computerUse raises the website send's card itself, as the main agent did.** Rejected by the
  developer in favour of Grok Bot's way: the approval is a question in the chat, not a card.
- **The main agent keeps the browser for sends alone.** Rejected: Grok Bot's main agent never
  drives the browser, and two drivers would fight over one task's page.

## Consequences

A send the user didn't name costs a second browser run (the Subagent opens the page again after
the yes). Auto Review reads the user's words from the root chat as the root's own task does
(`auto_review_runs._as_its_root_reads`), so a send the user named goes. A floor card a Subagent
proposed is found by the step that made it wherever it waits (`approvals.cards_of_call`), so it
shows live in the chat. A send that went at once and ended unknown is not looked for on the page,
as it wasn't before for the main agent; that stays a follow-up.
