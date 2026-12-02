# An Open item owns its work's card from the first write

Status: accepted (2026-11-14). Amends [An Open item has one card](2026-11-01-an-open-item-has-one-card.md):
a card of Atlas's own work no longer waits for its result or question to name its item. Supersedes
in part [A done item's result card stays](2026-11-07-a-done-items-result-card-stays.md): an item
closed as merged no longer takes its cards.

When work Atlas started itself (a Wake-up, a follow-up of its own, a connection's look) writes an
Open item and its card has no item yet, the card belongs to that item from then. Only the first
write claims it: a later write to another item leaves the card where it is, and `PublishResultCard`
or `AskUserQuestion` naming an item still decides. The user's own work (chat, Compose, their
discussion of a card), a saved routine's run and a brief claim nothing. An item closed as "merged
into X" hands its outstanding cards, and the closing work's own card, to X; a plain close still
takes its cards with it, and now finds a waiting draft's card too.

Why: a Wake-up that wrote its item, drafted an email and waited on Send left its card with no
item, because only a published result or a question tied the two (live run
2026-11-14-07-56-05-91292). The item read "Live card: none", closing it as merged left the draft
waiting, and the next Wake-up could neither join nor withdraw the draft by its item, so the user saw
two drafts to Dana. The card row exists from admission with an empty item, so the run's own first
write is the earliest moment code knows which item the work is about, and it is still the run's
choice, not a match code makes. A merge says the work lives on in X, so the card waiting on the
user lives on there too, where later work sees it, joins it or withdraws it.

## Considered options

- **Tie the card when it first waits on the user.** Rejected: a wait doesn't say which item, and a
  run that wrote two items would need a rule anyway.
- **Withdraw a merged item's cards, as before.** Rejected: the draft the user may still want
  disappears with the duplicate item, and the item it was merged into says nothing of it.
- **A table tying each approval card to an item.** Rejected: the card row and its nullable item
  already exist from admission.
