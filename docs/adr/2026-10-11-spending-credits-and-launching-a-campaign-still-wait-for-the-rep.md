# Spending credits and launching a campaign still wait for the rep

Status: narrowed by `docs/adr/2026-10-15-requests-authorize-ordinary-work.md`. Connected
research/lookup/enrichment credits may execute within requested scope; campaign sends and
launch/enrollment again require their specific review. The sequence of earlier decisions below
is retained as history.

Narrowed for explicitly requested Stacked campaign work by
`docs/adr/2026-10-13-requests-authorize-scoped-sales-work.md`: requested credit use, launches
and their record-keeping run after runtime scope verification. Every other credit spend and launch
still waits for the rep as described here.

`docs/adr/2026-10-10-the-reps-request-authorizes-execution.md` lets the rep's request carry out
the actions it asks for without a second click. Two kinds of action are kept out of it and still
wait for the rep's Approve on a card, even inside a task: spending the rep's credits in an app
(`credits.spend`: Apollo's email lookups, Clay's research) and launching an Atlas campaign in
Instantly or adding people to one that is sending (`instantly.send`). A request read slightly
wrong, a list larger than the rep pictured or a sequence with a mistake in it can burn a month of
credits or email hundreds of strangers, and neither can be undone; a card that shows the count,
the estimated credits and the balance, or the campaign's emails, people and schedule, costs the
rep one look. Everything else follows the rep's-request rule.

This narrows that ADR; it doesn't restore the general Approvals workflow. The two cards keep the
Approvals page and their place in the session where the rep sees the run's progress.

## Consequences

- Requested-action execution leaves these two kinds pending (`approvals.WAIT_FOR_THE_REP`); they
  execute only on `approval.decide`, never twice.
- The model is told these two wait, so it never reports one as done.
- The launch card's Approve still covers the campaign's record-keeping in the CRM
  (`docs/adr/2026-10-10-a-campaigns-launch-approval-covers-its-record-keeping.md`).
