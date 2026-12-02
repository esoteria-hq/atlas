# Events arrive by push, with an hourly catch-up

Google and Microsoft tell Atlas the moment something changes in a connection: Gmail through
`users.watch` and Cloud Pub/Sub, Calendar and Drive through watch channels, Outlook, Teams and
OneDrive through Graph change notifications, Meet and Google Chat through the Workspace Events
API. We build them for every product that offers them. New mail, calendar changes, a meeting
ending and a transcript arriving are on by default; the rest start off. An hourly catch-up reads
each connection's changes since its saved cursor (Gmail's history ID, a Graph delta link),
because both providers say a notice can be late or lost.

Old Atlas checked mailboxes every 10 minutes and rejected push because it had no public endpoint
(its ADR-783). Atlas aims to act on a reply within seconds, and a poller would be thrown away
once push existed.

## Consequences

- The gateway needs a second door for providers' notices, recognised by a secret on each
  subscription instead of a rep's token.
- Every subscription expires (Gmail's watch after 7 days, Outlook mail and calendar within 7 days,
  Calendar channels whenever Google says), so renewing them is a job.
- Simple rules, not the model, decide which events wake Atlas: Atlas's own sends, bulk mail and
  senders the rep muted are dropped.
