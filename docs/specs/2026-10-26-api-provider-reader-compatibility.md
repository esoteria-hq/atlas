# Read upcoming API providers before enabling them

Deploy the preparatory commit **Teach connection readers the four upcoming API providers**
before deploying the connector implementation. It adds Zoho CRM/Desk, Firecrawl and Mailgun
provider identities to connection readers, generated wire types, display names and exhaustive
desktop sign-in maps. It registers no apps or transports, so users cannot create these four
connections on that release.

Establish this preparatory release as the deployment's rollback target, then deploy the
implementation and configure its connections. The preparatory reader can list connections
created by the newer release against its migrated database; unavailable provider clients are
not executed. Do not roll an activated profile back to a release predating this reader update:
its closed wire union does not recognize the new provider identities.

This two-release order is required by CODING_STANDARDS.md's expand/contract rule. Schema
column preservation alone is insufficient when a new provider value becomes stored data.
