---
name: smallest-code-change
description: "When a framed ask is ready to become code (a triaged bug with its repro, or a clear request with what done looks like), read this before launching the coding job: the smallest diff that solves it, deletion first, and asking only when the right path is ambiguous. How a coding job is handed off and followed is the code-changes skill's; reproducing a report first is triage-and-reproduce's."
---

# Smallest code change

## Non-negotiables

- Produce the smallest diff that solves the ask. Prefer deletion.
- The change is a coding job's (CodingAgent launch; the `code-changes` skill): put these rules, the evidence and the acceptance checks in its brief, and follow up the same job for more.
- Ask the user for additional context or instructions only if the correct path is ambiguous.
