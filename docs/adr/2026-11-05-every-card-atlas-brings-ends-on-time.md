# Every card Atlas brings ends on time

Status: accepted (2026-11-05). Amends
[An Open item has one card](2026-11-01-an-open-item-has-one-card.md) and builds on
[The round starts Wake-ups](2026-11-05-the-round-starts-wake-ups.md). Spec:
`.scratch/card-lifecycle/spec.md`. Superseded in part by
[A done item's result card stays](2026-11-07-a-done-items-result-card-stays.md): an item closed as
done keeps a card that only reports what happened. Amended by
[A draft ends with its card and is never redone](2026-11-11-a-draft-ends-with-its-card-and-is-never-redone.md):
the tidy-up never redoes a card holding a waiting draft.

Every card Atlas brings on its own (a question, a ready-to-approve card, a money card, a stuck card)
has an end time: the earliest of the card's own moment, its Open item's deadline and the end of the
user's working day. The run that makes the card may set the moment (`useful_until` with why, on
PublishResultCard and AskUserQuestion); a moment later than the other two is cut back to them,
never refused, so the model can only make a card leave sooner. The working day ends at
`proactivity.rounds.day_end_hour` in the user's time zone, the hour the Round already uses. A card
that comes after that hour lasts to the end of the next working day. With no time zone saved, a
card lasts one whole day. A Finding fades off Home at the end of its day (or its own moment, if
sooner) and stays in What Atlas did. Stuck cards stay one per cause, end at the end of the day like
the rest, and come back the next time work hits the same block. Chat cards and documents keep their
own rules.

The work is split between code and the model by what each can be trusted with:

- **Facts are in code.** When an Open item closes, whoever closes it, its card is withdrawn in the
  same transaction ("Its Open item closed: <why>"). When a card's end time passes, it is withdrawn
  as gone unanswered. That check runs every five minutes on the engine's upkeep, whether
  proactivity is on or off and with no model call.
- **Judgement is in the hourly tidy-up's model.** It goes over every card on Home with its item and
  decides whether the issue is over (after checking the source), whether two cards are the same
  problem (merge them), whether an item's done-when is met (close it, and code takes its card), and
  whether a card is out of date. For an out-of-date card it starts a Wake-up for the item with
  `StartWakeUp`, the Round's tool and admission. That Wake-up's card replaces the old one, which is
  withdrawn "Updated: <what changed>". A card the user is working on (discussed with Atlas, a draft
  they edited, an approval on its way) is never replaced: the Wake-up adds a note to it instead.

A card that went unanswered is remembered on its Open item, whatever its kind: what it asked, when,
and when it ended. Silence is never a yes or a no, and the item stays open. The Round and Wake-ups
read that note and bring a new card for the item only when there is news since then, never the
same ask again. What counts as news is the model's call. Every withdrawn card keeps its reason in
What Atlas did, and Bring back works.

Why: on one day the developer's profile ended with about 90 cards on Home, and they stayed until
answered. A question left after two days, a ready-to-approve card after three, a stuck card never,
and a closed item's card only if the model remembered to withdraw it. The model alone missed cards,
and a card about a 3 pm meeting was still there at 3:01. Cards must also leave when the model
can't run (out of credit, proactivity off, a full queue), so the two rules that are plain facts
can't depend on it.

## Considered options

- **A fixed lifetime per kind of card** (a question two days, a draft three). Rejected: it says
  nothing about what the card is for. A card about a 3 pm meeting is useless at 3:01, and a card
  that came at 6 pm would end before the user saw it.
- **Let the tidy-up's model do all of it.** Rejected: it missed cards in practice, and when the
  model can't run nothing leaves, so Home fills up because something else broke.

## Consequences

The end of the working day is now a card setting as well as a Round setting; changing it moves
when every waiting card leaves. A card's own moment lives in its own table (`card_useful_until`)
rather than on `execution_cards`, because the previous release reads that table with `SELECT *`
into a fixed record.
