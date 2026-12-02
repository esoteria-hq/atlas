# A done item's result card stays

Status: accepted (2026-11-07). Supersedes in part
[Every card Atlas brings ends on time](2026-11-05-every-card-atlas-brings-ends-on-time.md): the
rule that an Open item closing withdraws its card, whatever the card is.

A card and its Open item are separate things. When an item closes as done, code withdraws only the
cards still waiting on the user about it: a question, a draft or change to approve, a stuck card.
A card that only reports what happened (a result, a Finding) stays, and ends like any result, at
its own moment or the end of its day. The card of the work that closes the item was already kept
and still is. An item closed as not needed, dropped or merged takes all its cards, as before.

The tool description says so, in the words the model reads when it closes an item: close a
finished item and report the outcome on a card.

Why: in three live passes the model kept a finished item open and rewrote it as a new goal, its
trace saying "If I close the item, its card leaves." The rule made closing an item and telling the
user about it pull against each other, and the model chose to tell. Grok Bot keeps the two apart.
A card is its own chat row with its own state ("Every card is a `send-message` transcript entry",
`~/code/grok-re/system-prompt/cards/CARD-STATES-AND-RELIABILITY.md:56`), and finishing a task
never touches it. A task is marked done only when the work is finished ("Set status: done only
when the work is actually finished", `~/code/grok-re/system-prompt/tools-all/TOOLS.md:1489`), and
completing it comes after the result is delivered ("complete it only after delivering the result",
`~/code/grok-re/system-prompt/latest-ce1748b/system-prompt.md:120`).

## Considered options

- **Keep every card of a done item.** Rejected: a question or a draft about something that is
  over would keep asking the user to decide what no longer needs deciding.
- **Only change the prompt, so the model knows its own card stays.** Rejected: under the
  one-card-per-item rule, news that finishes an item joins the item's existing card, so that card
  is the one that reports the outcome, and closing would still withdraw it.

## Consequences

A result card about an item that has since closed as done can say something that is no longer
the latest. It still leaves by the end of its day, and the tidy-up's model can withdraw it with
`withdraw_card` when it is out of date, as it can any live card.

Superseded in part by
[An Open item owns its work's card from the first write](2026-11-14-an-open-item-owns-its-works-card-from-the-first-write.md):
an item closed as merged into another hands its cards to that item instead of taking them.
