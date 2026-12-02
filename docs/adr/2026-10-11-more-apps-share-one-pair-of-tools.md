# More apps share one pair of tools

The 29 apps added by `docs/adr/2026-10-11-more-apps-sign-in-through-their-mcp-servers-first.md`
reach the model through one pair of tools, not a pair each as Google, Microsoft and Instantly have:
one searches what the rep's connected apps can do, the other runs one of those actions in a named
app, whether the app is reached through its MCP server or its API. Every tool in a toolset is
offered in every run whether or not the rep connected its app, so a pair per app would add 58
tools to every chat, and a model offered that many picks worse and costs more per turn. Chat,
routines and background work get both tools; Compose gets only the search and the reads, so a
draft never changes anything in an app.

What runs at once follows `docs/adr/2026-10-10-the-reps-request-authorizes-execution.md`, with
the same two exceptions as Apollo, Clay and Instantly
(`docs/adr/2026-10-11-spending-credits-and-launching-a-campaign-still-wait-for-the-rep.md`): an
action that spends credits, and launching a campaign or adding people to one that is sending, wait
for the rep's Approve on a card. Deleting, API keys, users, permissions, billing and buying
anything are refused by name, never offered in search results.

## Considered options

- **A pair per app**, as Google, Microsoft and Instantly have. Their names tell the model which
  app each serves, but 58 more always-offered tools is the cost; those three keep their pairs.
- **Offering only the tools of apps the rep connected.** Would let a pair per app scale, but the
  toolset is fixed per kind of run today and changing that touches every run.
