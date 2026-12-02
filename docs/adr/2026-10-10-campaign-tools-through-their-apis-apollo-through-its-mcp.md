# Campaign tools through their own APIs, Apollo through its MCP server

A campaign reaches the rep's own HubSpot, Pipedrive, Salesforce, Clay and Instantly through each
one's REST API, and the rep's Apollo through Apollo's official MCP server. Campaign work is bulk
and has to hear replies, and each vendor's MCP server falls short there: HubSpot's writes 10
records a request (its API 100), Salesforce's 1 (its API 200), Clay's researches a handful (its
API 100 and batches), none delivers events such as a reply or a bounce, HubSpot's and Close's
can't enrol anyone in a sequence, and Instantly's only mirrors its API. Apollo is the exception:
its MCP server covers finding and enriching people, which is all a campaign asks of it, at the
same 10 a call as its API, and a rep signs in to it without Apollo first approving Esoteria as a
partner, while a pasted Apollo key breaks Apollo's API terms. Atlas offers only Apollo's find and
enrich tools, never its send or sequence tools (Instantly is the one sender), and every Apollo
call that spends credits or changes a record waits for the rep's OK, whatever the server's own
tool annotations say.

This narrows `docs/adr/2026-10-09-google-and-microsoft-through-their-own-apis.md`, which ruled
MCP out for Google and Microsoft: there the servers were previews without send tools or events.

## Considered options

- **Every campaign tool through its MCP server.** Easiest to connect, but it loses bulk writes,
  events and sequence enrolment, and several servers expose send, delete and key-minting tools
  without labels (Smartlead's 170, Lemlist's catch-all `call_api`).
- **Apollo through its API.** Full control, but it waits on Apollo approving Esoteria's partner
  app; until then the only route is a pasted master key, which Apollo's terms forbid.
- **Smartlead as a second sender.** Skipped: its terms forbid outside automation, and Instantly
  does the same job.

## Consequences

- The engine needs an MCP client for Apollo, with its own allow-list of tools.
- HubSpot, Pipedrive and Salesforce sign in through Esoteria's registered app (vendor terms forbid
  pasted keys in a multi-company product); Clay and Instantly take a key the rep pastes.
- Untested: whether a token from a vendor's MCP sign-in also works on its API.
