# Requests authorize scoped sales work

Status: narrowed by `docs/adr/2026-10-15-requests-authorize-ordinary-work.md`. Requested
connected research/preparation credits retain scoped execution, while campaign sends,
launch/enrollment and outbound communication require their action-specific card. Supported
ordinary edits use the current requested-work policy. The original decision below is historical.

An explicit rep request to run a campaign authorizes using their connected tools, spending those tools' credits and launching the requested campaign without another approval card. Atlas asks for missing decisions, and Atlas-supplied paid work still waits for acceptance of its dollar amount. This narrows `2026-10-12-external-actions-wait-for-exact-review.md`,
`2026-10-11-spending-credits-and-launching-a-campaign-still-wait-for-the-rep.md` and
`2026-10-10-a-campaigns-launch-approval-covers-its-record-keeping.md` for requested campaign work; scoped connected execution now reuses durable action receipts and authenticated runtime scope checks. Other actions retain their review cards.

Authority stays within the requested audience, count, sender, sequence and schedule. A connected tool failing does not authorize charging for an Atlas-supplied replacement. Stop, corrections, current exclusions, account boundaries and reconciliation of uncertain outcomes still apply.

Implementation covers connected sales lookup/enrichment/research, requested campaign preparation,
launch/enrollment, sales outreach and campaign record-keeping when the exact stored effect matches
the rep's scope. The server's scope decision supplies execute_stacked; a tool argument cannot.
Uncertain results remain unknown and are not repeated automatically. Generic launch APIs unable
to expose current recipients cannot bypass authoritative exclusions. Stackless is no longer
deferred: its billing and suppliers are in
`2026-10-15-stackless-work-is-paid-from-an-atlas-balance-at-supplier-cost.md` and
`2026-10-15-stackless-uses-blitz-for-data-and-instantly-for-mailboxes.md`. Atlas-funded lookups,
dollar charges and Atlas mailboxes are offered only to a Profile set up for them, each only on an
accepted Sales quote; a request naming the rep's own tools stays Stacked.

Accepted Sales quotes as built (2026-10-16): for a campaign Atlas runs, the accepted Sales quote
that funds it, read from the server's own records of the campaign operation (never a tool
argument), is shown to the scope check, and the campaign launches with no other card only when
that check allows the effect with an explicit execute_stacked true (a check keeping the card,
execute_stacked false because the rep asked to review it first, or one leaving it out, holds each
email or launch on its card even with a paid quote), and only for the one campaign it funds: the
first planned in its task once it was paid.
A second campaign, in the same task or once the quote settled, waits on its cards as any Stacked
one does, or Atlas proposes a quote of its own.
