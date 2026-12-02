# One policy decides every fresh read

Status: accepted (2026-11-05). Keeps
[Event workflows own receipts before admission](2026-10-15-event-workflows-own-receipts-before-admission.md)
and [New source observations fence action reviews](2026-10-15-new-source-observations-fence-action-reviews.md)
as they are.

Before an observation's work starts, its source is read again. Each source family's adapter
(`*_event_context.read`, and two small ones in `event_context`) now only reads. It returns what it
read (`fresh_reads.Fresh`), or raises an outcome: `Gone`, `Settled`, `Unreadable` or `Transient`,
or one of the read errors the policy maps in one table. `fresh_reads.prepare` then decides what
the work does, in one order for every source:

1. Work the run no longer owns is left alone.
2. With proactivity off, the work is made ready.
3. Once what admitted it no longer holds, it is fenced.
4. A fresh read starts it, and settled work completes.
5. An unreadable source is recorded where its health is read, then retried quietly or its card
   made stuck.

This order is the rule. Each of the nine copies of it had drifted. Four of them made a "restore
access" stuck card for work the user had stopped, or had read with proactivity switched off.

Two rules came with it:

- **Every read has a time limit, set by its family:** 30 s, and 60 s for a Device, whose read is
  up to four asks of 15 s each. A timeout, a network error and an unanswering Device are
  transient for every source.
- **The source-problem record goes where health is proven.** Slack's health is proven by its
  fresh read, so only Slack's read records its failure, under the `slack` position, which the
  next successful read clears. Google's, Microsoft's and the Device's health are proven by their
  collectors and notices. One resource failing to read there is not an outage, and recording it
  would mark the whole source interrupted. A family names its health product in its `Reader`.

The fence ADR's checks don't move. Every adapter still rechecks its binding, grants and ownership
after each await (`source_authority.guarded`). The policy decides only what a failed check
leads to.

The trade-off: an adapter can no longer handle one of its own outcomes in its own way. A source
whose failure needs a different end must say so in its `Reader`, as first discovery's batch does
through its run kind, so every exception to the rule is in one place.
