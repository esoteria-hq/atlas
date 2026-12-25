# Needs you suggests an answer, and puts what is about to lapse first

Status: accepted (2026-12-25). Amends the order in `docs/specs/2026-10-31-needs-you.md`.

People run more work at once than they can read about, so the work waits on their answers. Dream
(dreaminbox.ai) and Agentbox, by the same founder, take this up: "decision compression" groups what
needs the same answer, and Agentbox's agents end with a recommended option taken in one key. Read from
their public pages and Agentbox's public repository on 2026-12-25; nothing was taken from either.

Atlas already does the first. A card group decides many alike cards with one press
(`2026-11-09-one-card-for-many-approvals.md`), one missing connection is one card
(`stuck_cards.asking_to_connect`), and one lost connection holds what waits on it. Two things were
missing.

## Decision

- **Atlas may suggest one answer to a question of its own work.** `AskUserQuestion` takes `suggested`,
  one of the options word for word, and `suggested_why`, the fact that points to it. They reach the app
  as the option's `primary` style and description, which an older app already draws, so no wire type
  changed. The card marks the option Suggested with the fact under it, and the question's row in Needs
  you says both and offers that answer as its key, which waits out the usual Undo.
- **On a weighty question only holding back may be suggested.** The tool's words say so, and the engine
  checks (`floor.answer_clear`): when the question or any option is about money, access, or something
  signed, deleted or cancelled, every clause of the suggestion must leave things as they are or find
  out more. "Hold the payment until they confirm by phone" may be suggested; "No, use the new account"
  may not. The option named in `danger` never is. The check reads English words, so it is a second guard
  behind the model's judgment, and it errs towards suggesting nothing. A question that suggests nothing
  is as before.
- **A card waiting on a yes that ends by noon tomorrow goes first within its group.** Then the most
  money, as before, then the soonest end, then the newest. Only a real end counts (`CardEnd`). The
  boundary is a time of day, so the order holds still while the user works. Questions and stuck work keep
  their order: they also leave at the end of the working day, which `CardEnd` doesn't say, so sorting by
  it would put the one that stays above the one that goes tonight.

- **One batch press is one card group, named by who it reaches.** The page's Send key counted every
  everyday draft on it, while the engine decides only the first card's group, so "Send 3 drafts" could
  send one, and the order of the list chose whose. It now offers the first group with two or more,
  "Send 2 drafts to Jordan and Kai", as `2026-11-09-one-card-for-many-approvals.md` already had it:
  drafts of unrelated work are decisions of their own. A group's press belongs to the window, as a
  single send's does, so its card and the toolbar can't press it twice. When the Undo runs out the
  cards are read again: one changed, set aside or decided meanwhile stops the press, as does the user
  sending one of them on its own, and the toast says which happened. The engine still checks each card as it goes and names any it leaves. When no answer
  comes back, the toast says some may have been sent, never that nothing was.

- **A row's Send is its card's Send.** It went at once, with no Undo, and always as version 1, so a
  draft revised since was refused. It now sends the version shown after the same Undo, or says why it
  didn't.
- **Money in another currency is ranked by about what it is worth**, from a table kept by hand and used
  for order alone; 10,000 yen used to come before $900.

An answer still settles only what was asked. No action that needed a card goes without one.

## Considered options

- **Always the soonest end first.** Rejected: it lost more money to lapses than today's order
  (`evals/needs-you/README.md`).
- **Say how long is left on each row.** Left out: rows show no time, by the user's earlier choice. The
  open card says when it ends.
- **Group questions that would take the same answer.** Not now: each question belongs to one Open item
  and carries that item's facts, and nothing shows the same question being asked twice.
- **Take the suggestion by itself after a while.** Rejected: silence is not an answer.
