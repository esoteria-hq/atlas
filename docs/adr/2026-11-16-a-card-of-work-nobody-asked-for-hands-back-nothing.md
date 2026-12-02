# A card of work nobody asked for hands the user nothing to do by hand

Status: accepted (2026-11-16). Amends
[Work nobody asked for does the work first](2026-11-14-work-nobody-asked-for-does-first.md),
which left this check out until real cards still asked.

A card from a Wake-up or an Open item's check carries no Your move line, and its words never ask
the user to connect an app. What the user must do there is a card with its button: a draft or an
approval for an action Atlas prepared, the Connect card for a missing connection, a question for a
decision only they can make. `PublishResultCard` refuses a `your_move` in that work, and words
asking to connect an app that isn't connected, and tells the run to do the work, make it that
card, or say what blocks it; an app this Atlas can't connect is never asked for at all.

Why: live on 2026-11-15 (eight runs, deepseek-flash), every Your move line a Wake-up wrote handed
work back. "If you want it off the board, you'd need to close it in Linear or add a Done state
first" (`2026-11-14-23-47-49-86892`), "Approve the comment on ENG-42, and if the issue should close,
add a completed state" (`2026-11-14-23-39-42-75671`), "Sign the order form and send it to Dana …
unless the DocuSign copy already went through" (`2026-11-14-23-39-18-75358`), "If you want it
chased, connect GitHub and I'll hand … to a coding job" (`2026-11-15-00-00-34-6419`). The tool's
description already said a Your move line is only what Atlas can't do and that a result asking
the user to do something is not a result; the model wrote them anyway, so the rule moved into the
check. Grok Bot has no such line: what needs the user is a card the model chooses or the server
adds ("Only when a decision really needs the user; otherwise it decides and carries on", and the
Connect card where "the connect card is the ask", `~/code/atlas-studies/grokbot/CARDS.md:22,41`).

A routine's run keeps the line: the user asked for that work, and its report may name a next step
only they take ("Call the three heads of sales this week").
