# A copy Langfuse may have taken is never sent again

Status: accepted. Amends
`docs/adr/2026-10-17-traces-stay-in-the-profile-and-copy-to-a-private-langfuse.md`.

Langfuse 4.70.0 files a span it is sent twice as two: measured on our own Langfuse, two spans
sent again with the same trace and span ids read back as four, and a changed span as a third
beside the first. Until now a copy whose answer was lost (a read timeout, a 502 from something
between) waited and was sent again, so a slow Langfuse doubled a run's steps, tokens and cost
there, silently, in the place Admins read to judge a run.

So a Trace's copy goes at most once. A send Langfuse certainly did not take (no connection, a
4xx, a 503, an answer that is not Langfuse's) waits and is tried again, as before. A send it may
have taken counts as sent: its item leaves the outbox, a warning names it, and the profile counts
it (`atlas trace size`, the `atlas_langfuse_maybe_missing` metric and its alarm). The same rule
shapes every later addition to a trace that is already there: a coding job's later calls, and a
card's press recorded after its run was copied, are sent as their own new spans, never by sending
the trace again. Deletions, expiries and scores are still retried: sending one twice changes
nothing.

The Trace in the profile is whole either way (`atlas trace show`); Langfuse is the copy.

## Considered Options

- Keep retrying (at least once): rejected. A doubled run misleads without saying so: its cost,
  step count and any test set or grade built on it are wrong. A missing step is rare, is counted,
  and the profile still holds it.
- Ask Langfuse what it holds after an uncertain send and send only what is missing: the better
  end state, not built. Its read API takes minutes to show what it took, pages at 100, and reaches
  back one day, so it needs a wait and a fallback to this rule anyway.
- Rely on Langfuse to deduplicate: it does not when read, and its v4 notes say repeated spans
  are not reliably merged. One span filed three times was seen as one an hour later, so its
  store may merge repeats in its own time; nothing says when, and until then every total is wrong.

## Consequences

- A Langfuse that answers slowly loses the copies it was slow on, instead of doubling them; the
  alarm on the count says so the same day.
- Nothing puts a lost copy back: an Admin reads that run in the profile.
