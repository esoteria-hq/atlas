# A question goes last and ends the turn

Supersedes `2026-10-23-chat-questions-and-subagent-findings-do-not-block-independent-work.md` for chat questions.

In a chat, Atlas asks Grok Bot's way: a question is a `SendToUser` widget, one question with 1 to 6 options (`label`, `value`, `style` default, primary or danger; `multiSelect`, `allowCustom`, `dismissOnMoveOn`), sent as the last call of the turn, and it ends the turn. Atlas finishes everything that doesn't depend on the answer first and sends what it found as a message before the widget. The user's pick, or their own words when `allowCustom` lets them type, arrives as their next message, which the model reads as the option's `value`; a dismissed widget is a decline Atlas carries on from and never asks again. A widget with `dismissOnMoveOn` is dismissed when the user writes something else instead; without it, what they write may or may not answer it. `ask_user` and its optional, non-blocking chat question are gone: a question that waits beside continuing work let weaker models ask early and keep guessing, and gave the user two places to look (`.scratch/atlas-harness-v2/spec.md`, Talking).

Runs outside a chat keep a question of their own, `AskUserQuestion` (the old tool's arguments: 1 to 3 questions, `happened`, a card's `heading` and Open item): Compose shows it in its conversation, and a wake-up's or Open item check's work shows it on its card, where no `SendToUser` exists. Both kinds are read by one reader (`store.question_steps`), so the question card, the answer and Atlas's notes treat them alike, and a question stored under `ask_user` still shows and takes its answer.

## Consequences

- An old `ask_user` call (a stored session, or a model that remembers it) reads as a `SendToUser` widget when it asked one question with options; otherwise SendToUser refuses it and says what to send instead. Outside a chat, where SendToUser isn't offered, it is refused with AskUserQuestion among the tools named.
- Atlas no longer asks while it keeps working in a chat. Finished Subagent findings are still delivered as they come, as before.
- Whatever the user writes while a widget waits continues the turn, so the card goes either way; `dismissOnMoveOn` decides only whether Atlas reads their message as a decline.
