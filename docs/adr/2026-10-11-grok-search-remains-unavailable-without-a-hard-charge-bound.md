# Grok search remains unavailable without a hard charge bound

Atlas retains [Tavily as its web retrieval backend](2026-10-10-web-search-through-tavily-not-openai.md).
Optional Grok web/X research is unavailable: the public contracts examined on 11 October 2026 do
not establish a finite provider-enforced bound covering every billed resource. This is a limit of
the evidence we have, not a claim that such a contract can never exist.

[Official X Search parameters](https://docs.x.ai/developers/tools/x-search) constrain handles and
dates but publish no maximum number of fetched posts, profiles or thread context. [Pricing](https://docs.x.ai/developers/pricing)
counts parent/quoted posts and returned profiles as well as tokens. [Web Search parameters](https://docs.x.ai/developers/tools/web-search)
restrict domains and optional image processing; they do not establish an all-resource dollar ceiling.
A turn limit bounds turns, not resources within a turn. Narrowing dates, cancelling locally or
truncating returned text cannot prove the amount already billed remotely.

[Cost Tracking](https://docs.x.ai/developers/cost-tracking) supplies an inclusive post-request
`cost_in_usd_ticks` receipt. It supports settlement but does not constrain the charge before dispatch.

An eventual adapter needs a documented hard bound on input, reasoning/output and retrieval tokens,
web calls, X posts (including parent/quoted items) and profiles, plus settlement/cancellation
receipts. Reserve that bound against the rep's task family and Profile before dispatch. Treat
missing receipts as uncertain reservations. Limit retained output, preserve exact citations and
provider observations, mark retrieved content untrusted and isolate reuse by Profile/query.
Atlas cannot apply its own retention/provenance controls inside vendor search; this tradeoff needs
another decision before enabling it. Code, media and remote MCP tools are excluded. No model name
or present-day price becomes an invariant. Ticket 20 stays blocked; no paid feasibility call was made.

The [Responses contract](https://docs.x.ai/developers/rest-api-reference/inference/responses), checked 2026-10-11, publishes create, retrieve, delete and compact operations. Stored response deletion is not a guarantee that a running search stopped or that its charge ceiling was enforced. The published page provides no cancellation guarantee for all billable search resources. Its compatible output-token/tool-call fields also do not establish a maximum count of posts, parent/quoted posts, profiles or retrieved context. Therefore unknown or cancelled work would need a full finite reservation, which cannot yet be established. No API call was made for this feasibility audit.
