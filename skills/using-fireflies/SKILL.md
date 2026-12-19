---
name: using-fireflies
description: "When the user wants Fireflies meeting transcripts, summaries, action items, soundbites, or channel lookups, read this before your first Fireflies step."
---

# Using Fireflies

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches Fireflies through Hosted vendor MCP (`https://api.fireflies.ai/mcp`). The existing
connection supplies authentication; do not install another client or collect credentials to follow
a source skill.

## Supported work

Search meeting transcripts, fetch full transcripts, summaries, action items, active meetings,
analytics, channels, soundbites, and contacts through `SearchAppActions` and `RunAppAction` using
the stable app identifier `fireflies`. Sharing meetings, creating soundbites, or changing access
follows the current runtime review rules.

Read `references/workflows.md` for the task procedure. Discover the exact operation schema before
calling it and select the requested account. Describe missing capabilities honestly; guidance
cannot add a tool, grant or plan feature. Only tools offered in this run may execute.

## Results and repair

Keep native meeting IDs, source/account identity, timestamps and any next-page handles. Separate
complete, partial and empty results. Read back a changed target or retain an authoritative receipt
before claiming completion.

Use the returned distinction between reconnect, missing permissions, unavailable feature, rate
limit and temporary failure. Existing review, Compose and routine-source rules remain authoritative.
