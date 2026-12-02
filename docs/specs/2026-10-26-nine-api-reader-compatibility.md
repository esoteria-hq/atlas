# Read nine upcoming API provider identities before activation

Deploy the reader-only commit for Exa, Apify, Bright Data, AgentMail, Twilio, WhatsApp Business,
Microsoft Dataverse, Glean and Zoho Books before their implementation release. It adds closed
wire identities, display names and exhaustive desktop sign-in maps. It registers no integration
and cannot create these connections.

Establish that preparatory release as the rollback target before enabling the implementations.
A release predating these reader identities cannot list a profile containing the newer provider
values. Keeping both commits on a branch does not establish the required deployed rollback target.

This extends the same expand/contract procedure as the preceding four API integrations.

The rebased preparatory reader is `fc8357e265a2fd99bd14421551d1b5e3a7bb87a8`. If the preceding
four-API batch has never been deployed, first deploy its reader-only milestone
`520913030f2266b070f6eeea7492a905513bbb9f` and establish it as the rollback target. The nine-provider
reader already contains that earlier batch's implementation. Deploy each reader milestone
before the first release able to create the identities it introduces; do not deploy the whole
branch directly onto a pre-preparatory rollback target.
