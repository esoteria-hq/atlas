# A campaign's launch approval covers its record-keeping; spending credits waits for the rep

Status: narrowed by `docs/adr/2026-10-15-requests-authorize-ordinary-work.md`. Requested
ordinary record-keeping and connected research credits may execute within scope; campaign
sends and launch/enrollment require their specific review. The earlier decisions below are
retained as history.

Narrowed for explicitly requested Stacked campaign work by
`docs/adr/2026-10-13-requests-authorize-scoped-sales-work.md`: requested credit use, launches
and their record-keeping run after runtime scope verification. Every other credit spend and launch
still waits for the rep as described here.

Instantly records nothing in the rep's CRM by default (its CRM links import leads; logging back
needs a workflow someone builds or a tool like OutboundSync), and the CRM's own mail capture misses
campaign mail, which goes from separate sending domains to people not yet in the CRM. So Atlas
records a campaign in the CRM itself: the people and their companies, each email sent, each reply
with its text, bounces, unsubscribes and interest. The rep's Approve on the campaign's launch card,
which lists this record-keeping, covers those writes as they happen over the following days; a
card for each would bury the rep. Creating a deal, moving a deal's stage and any reply to a person
still get their own card. Separately, spending the rep's credits (Apollo enrichment, Clay
research) shows the cost and waits for the rep's OK, although it reaches no one, because nothing
else stops a mistake from burning through them. Both cards still wait for the rep under the
rule that the rep's request carries out what it asks for
(`docs/adr/2026-10-11-spending-credits-and-launching-a-campaign-still-wait-for-the-rep.md`).

This is the one exception to the Rolodex decision
(`docs/adr/2026-10-10-atlas-keeps-its-own-rolodex.md`), that Atlas never keeps the CRM up to date
in the background. Its
reason, that the CRM already logs the rep's mail and meetings, holds for the rep's own inbox and
not for campaign mail, which nothing else records. Atlas still writes nothing about the rep's
everyday mail or meetings, and records only what its own campaign did.

## Consequences

- Before adding a person, Atlas searches the CRM, so a contact Apollo already pushed is reused,
  not copied.
- When Instantly is connected, Atlas asks once whether something already records its mail in the
  CRM; if so, Atlas leaves mail logging to it. The API shows OutboundSync or Zapier webhooks but
  not Instantly's own workflows, hence the question.
