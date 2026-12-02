# Glean workflows

## Answer from company sources

1. Select the intended tenant and user account. Narrow the question before searching.
2. Search with a bounded pageSize and the documented datasource selection if useful.
   Use `requestOptions` only as its discovered schema permits.
3. Read the most relevant document IDs through `get_documents`. Inspect per-document
   errors; search visibility does not guarantee all content can be retrieved.
4. Answer using the returned evidence and source links. Distinguish document dates,
   missing sources and partial search failures from your own inferences.

## Find a colleague

Use a focused `find_people` query, or `get_people` for known IDs/emails. Continue an
opaque cursor only with the original query. This connector uses the standard directory
mode; it does not export the full directory. Do not treat an empty result or 404 as proof
that a person is absent from the organization when permissions may hide the profile.

## Connect or repair access

Use the exact `https://<instance>-be.glean.com` backend from Admin > About Glean,
and a USER token for the intended person. Atlas reads self with no requested IDs and
permits the documented stored-SSO fallback. A missing or ambiguous self identity refuses
setup. Custom domains and GLOBAL impersonation require separate support. Reconnect
expired or revoked tokens; scope changes also need a replacement token. A 403 remains
a permission/scope failure, not a reason to switch accounts silently. Respect 429 delays.

## Supported carryover

The recovered Glean search/document/people guidance is adapted to these Client API
reads. Memories, code-agent execution, external tools/call, MCP server administration,
Platform experimental payloads and company-wide permission changes are separate
features. No source authentication script or third-party OAuth client identity is
installed. Guides remain internal and model-directed, across eligible chat, helper,
Compose and routine contexts under their existing account/tool restrictions.
