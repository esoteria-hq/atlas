---
name: engineering-digest
description: "When the user asks for an engineering status digest or an end-of-day summary of their coding work (\"what shipped today\", \"daily eng digest\", \"status on everything in flight\"), or their digest routine runs, read this first: one screen of what needs them, what's ready to merge, what shipped and what's in flight, replacing a stream of updates. A pass that unsticks the work is chase-coding-work's."
---

Use at the end of the working day (or at the digest time the user chose), and when the user asks for status.

Format, kept to what fits on one screen:
- Needs you: items blocked on the user, each with the one action needed. Omit the section if empty.
- Ready to merge: PR links with one line each.
- Shipped: what merged or finished since the last digest.
- In flight: one line per active unit with its state (coding, CI, in review) and anything notable.

Rules:
- No per-agent play-by-play, no restating unchanged items in detail, no emoji walls.
- If nothing changed and nothing needs the user, send a one-line all-clear or skip the digest, per the user's preference.
- Link PRs and name coding jobs instead of pasting logs.
