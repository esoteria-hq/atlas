# A spoken "approve" sends everyday cards only

Amended by [2026-11-16-a-spoken-yes-needs-a-lit-card-and-first-three-confirmation.md](./2026-11-16-a-spoken-yes-needs-a-lit-card-and-first-three-confirmation.md): lit cards only and confirmation for the first three spoken approvals per kind.

Replaced in part by `docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`: the
5-second Undo is gone, and only money and "Add rule?" cards are click-only, so a spoken "approve"
now decides a website send too. The text below records the original decision.

Brand v5 makes voice the first way to act in Atlas's own window: the rep holds the Compose key and
says "approve", "make it shorter" or "not now", and the lit card carries it out after a 5-second
Undo (a click waits out the same Undo). This reverses "nothing approves by voice" for the
everyday cards only: a one-off message, an invite or a record change (Send, Apply). A card that
spends money or credits, changes anything in a money app, or reaches many people at once (Pay,
Launch, credits spent, a sequence launched), and one Atlas can't show plainly (a tool action, a
raw Google or Microsoft request), still waits for the rep's click. So does a send on a website
(decided October 15, 2026, in the card-system interview), as it may post publicly. Saying "approve" on one of
those does nothing and Atlas says it needs a click, while "not now" and edits still work by
voice. Each decision tells the engine whether it was clicked or spoken, and the engine
refuses a spoken approve on a click-only card, so the rule holds even if the app gets it wrong.

## Considered Options

- Voice approves every card: rejected, because a misheard word or the wrong card lit would cost
  money or reach a whole list, which Undo can't reliably catch.
- Voice never approves, only edits and dismisses: rejected, because Akash's design makes voice
  the first way to act everywhere, and for one message the risk is small and Undo covers it.
- Skip click-only cards when choosing the lit card: rejected, because the rep is looking at the
  card they mean, and approving a different one silently would be worse than refusing.

Superseded by `2026-10-29-auto-review-checks-actions-under-a-code-floor.md`: only money and spending cards and "Add rule?" cards need a click; a spoken approve decides every other card, however many it reaches (the floor still keeps a send to many on its card), and a decided card goes at once, with no Undo window.
