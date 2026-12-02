# Every finance change waits for a Finance card

`docs/adr/2026-10-10-the-reps-request-authorizes-execution.md` lets the rep's request carry out
what it asks without a second click. Atlas's finance connections (Stripe, Link, Ramp, Brex,
Mercury, Expensify, Navan, QuickBooks, Xero) are kept out of it entirely: reading goes ahead,
and anything else, from attaching a receipt or editing a memo to sending an invoice, refunding a
charge or buying something, waits for the rep's Approve on a Finance card, inside a task and in a
routine alike. Money that has moved can't be called back, and the rep chose one rule with no
exceptions over a line between "small" and "real" changes that the model would have to judge.

Atlas never moves money between bank accounts, even with a card: no Mercury, Brex or Stripe
transfers or payouts, no bill pay and no QuickBooks Payments charges. Mercury and Expensify are
read-only. A sales rep has no need of them, and a wrong transfer is the one mistake nobody can
undo.

A purchase is the one Finance card the rep doesn't answer in Atlas: Link always asks for Allow or
Deny on the rep's phone, so the card (`finance.buy`) shows what is bought, where, for how much and
with which card, and follows Link's answer (Allowed, Denied, Expired after 30 minutes) rather than
asking twice. A Ramp Agent Card purchase does the same if Ramp asks the rep itself; otherwise the
card's Approve is the yes.

Amended by `2026-10-29-auto-review-checks-actions-under-a-code-floor.md`: a Ramp purchase's Approve pays only with the user's passkey (`atlas/approvals/spend_approval.py`), the floor's rule for money. A Link purchase is still answered in Link (`2026-11-01-link-approves-its-own-purchases.md`).

## Consequences

- `finance.write` and `finance.buy` join `credits.spend` and `instantly.send` among the kinds that
  wait for the rep (`approvals.WAIT_FOR_THE_REP`); each executes at most once.
- A Finance card has no Edit: the rep asks Atlas for a new card. Execution reads the current state
  again first (an invoice paid meanwhile, a charge already refunded) and does nothing when the
  card no longer holds.
- Which of a provider's operations is a read is Atlas's own list, never the provider's labels or
  an MCP server's annotations.
