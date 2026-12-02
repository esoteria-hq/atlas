# A draft and the work that prepared it count once

Status: accepted; refines `2026-10-17-financial-benefits-have-identities-independent-of-cards.md`.

On October 24, 2026, Home said "$740,000 in play" for the waiting draft to Halvard while the money line under it said "Grow $1,480,000". The draft and the result card of the work that prepared it had each been researched, and their research named the deal's record differently, so the deal became two benefits, and only the money line counted both. Every in-play figure (Home's waiting line, its money line, What makes it up, a routine's figure) now reads one count, `financial_accounting.in_play`. That count includes a benefit while any of its cards counts. An approval card always counts. The Atlas card of a piece of work counts only when the work prepared no approval card carrying finite money, because the result it reports is what those approval cards bring about. When the work prepared no such card, its own figure counts.

**Which cards count (amended 2026-10-26).** A draft the user dismissed still counted, so Home's in-play total and What makes it up kept money the user had said no to. A card's figure now counts only while the card may still bring the money about:

| The card | Counts |
|---|---|
| Waiting (`pending`), approved and going (`sending`) | yes |
| Sent (`sent`), or may have gone (`unknown`) | yes, until the goal ends or the money is realized |
| Didn't go, with Try again in front of the user (`failed`) | yes |
| A failed one the user dismissed (`failed_card_dismissals`) | no |
| Dismissed by the user, or withdrawn or replaced by Atlas (`dismissed`) | no; Bring back counts it again |
| An Atlas card the user dismissed, or Atlas withdrew (`execution_attention.declined`) | no; Bring back counts it again |

A dismissed draft still marks the work that prepared it as having prepared one, so the work's own figure does not take its place: the money the work found was to come through that draft, and the user said no to it. (A helper's draft withdrawn so the helper could report back is the one exception, as before: it never marked the work.)

**Approval cards from one piece of work (amended 2026-11-18).** On November 18, 2026, one Wake-up read "We could consider a $70,000 pilot after scope approval" and prepared two approval cards, a reply to the buyer and a comment on the Linear issue. Each card's research named the pilot from its own app, so the pilot became two benefits and Home said "In play · Grow $140,000". Approval cards that one piece of work prepared now count once when their benefits have the same book, currency and amount in play. The piece of work is the one this ADR already walks to from an approval card, which is its task's root, or the Atlas card a follow-up task belongs to. The benefit of the earliest card stands for the group. Each card still shows its own figure, and the other benefits put nothing in play. A benefit that also has a counting card from other work stays counted on its own. Different amounts from one piece of work count separately. Equal amounts are combined even when they might be two deals, the conservative choice `2026-10-17-financial-benefits-have-identities-independent-of-cards.md` makes for uncertain claims on one reference.

We rejected linking the cards at identity time, as under Considered Options. Identity rests on the resource each card's research cites, and here the two researches cited different apps. We also rejected holding a sibling card's research until the first card's finished, so it could find and link to that benefit. That still leaves the link to the model, which can miss it as it did on October 24.

**Considered Options**

- **Key the money by the Rolodex deal, with the latest figure winning.** We rejected this because a card's Rolodex deal is the largest open deal of whoever it reaches, not necessarily the money it is about. Two independent orders for one client would merge. The identities ADR keeps those separate.
- **Link the two at identity time, so the result card shares its draft's benefit.** We rejected this because identity rests on the resource that the research cites, and the model already links benefits through financial history when it finds a match. Here the research did not find the match.
- **Total only on the desktop.** We rejected this because it would be a second count that could drift from the engine's again.

**Consequences**

- When the work's own research and its draft's research disagree on the figure, the draft's figure is the one in play. The user decides on the draft, and it holds the exact words that would go out. The result card still shows its own figure, and How? explains it.
- Realized money is still recorded per benefit. Evidence of one payment could in principle be recognized under both benefits. This change does not address that.
