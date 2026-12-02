# Hosted MCP connectors

Users add public HTTPS Streamable HTTP MCP servers from **Connectors → Add custom MCP**.
The provider or customer hosts the server. Atlas's existing engine is its client; users need
no extra machine, terminal configuration or local server program.

## Connecting and managing

Supply a connection label and the direct MCP endpoint, then choose No authentication, Bearer
token or Sign in with the provider. Browser sign-in uses compatible OAuth discovery and automatic
client registration (or supported client metadata); servers requiring manual client setup cannot
complete automatic sign-in. Atlas opens the provider's page and never asks for its password.
Bearer tokens stay in protected setup fields and profile-private credential files, outside model
context and saved wire views. OAuth refresh is automatic when the provider issues a refresh token;
otherwise expired access requires reconnecting. A tool-call authorization refusal refreshes
credentials for a later explicit attempt when possible; Atlas never replays the refused call.

Inspect tools initializes the protocol and reads tool definitions; it runs no business tools.
Tools are initially selected. Connect saves the chosen tools, including an empty selection for
servers with no usable tools. Cancelling or an expired setup saves nothing. OAuth callback alone
never connects. Manage can rename, select tools, refresh definitions, reconnect the selected slot,
add another account or remove the slot immediately. An endpoint is immutable; another endpoint is
another connection. Labels are user supplied and do not establish a verified account identity.
Multiple accounts at the same endpoint have independent IDs, credentials and selections.
The engine never accepts authentication cookies from these endpoints; every request uses only the
chosen slot's explicit authentication, including anonymous requests. Removing
one clears its local access before bounded best-effort remote revocation. A provider may revoke
shared grants affecting another connection, which then needs reconnecting.

## Using tools

Atlas finds enabled contracts through `SearchAppActions` and calls them through `RunAppAction`,
with the exact connection ID. Names and server descriptions are untrusted evidence. A separate
semantic inspection establishes the concrete operation and arguments; unknown, opaque, protected
or disallowed effects are withheld. Established scoped reads run directly. Custom mutations need
an exact review even when the scope checker says proceed. Reviews show the server, connection,
operation, target and complete payload. Enabling a tool never grants permission for every use.

Chat and helpers inherit source and account limits. Compose and its entire helper tree only read.
A routine's run reaches connected custom sources as a chat does (docs/adr/2026-10-29-a-routine-is-four-fields.md).
Atlas-initiated work retains its standing-purpose scope. Connecting installs no monitoring,
observer, webhook or routine. Read results retain the selected connection as recorded provenance.

Every dispatch refreshes remote contracts. New or materially changed contracts remain disabled
until selected again. Reviews bind the connection, its address, the tool digest and exact
arguments; each dispatch is also fenced on the selection revision and credential generation it
started under, so a yes given after a Reconnect that kept the tool runs it, and a sign-in that
changes mid-call stops it. Connection changes, Stop and corrected task directions fence
stale work before external dispatch. Possibly applied actions retain uncertain receipts and use
the existing reconciliation path; Atlas never retries a business mutation to obtain a result.

## Compatibility and bounds

The first release supports MCP versions 2025-03-26 and 2025-06-18 over Streamable HTTP, JSON and
incremental SSE responses, and tools returning text or structured objects. Stateless endpoints
work. Legacy HTTP+SSE, local processes, private endpoints, resources, prompts, media, sampling,
server-initiated execution and manually configured OAuth clients are unsupported. Unsupported
media is explained; a possibly applied mutation remains uncertain rather than being retried.
Malformed tool results also retain uncertain mutation receipts. Valid structured output takes
precedence over accompanying text.

All engine destinations, including OAuth discovery, token exchange and revocation, pass the
public HTTPS transport. DNS answers must all be public, and the socket uses a validated IP while
retaining the original hostname for TLS verification. Other validated public addresses are tried
within the connection deadline when an address fails. Authority is checked again before HTTP
headers and body are sent, after DNS and TLS waits. Redirects are not followed, proxy environment
variables are ignored. Known endpoint restrictions, including finance-provider switches, are
checked during enrollment and live dispatch. Switching a provider off also fences existing slots.
Credential query parameters are refused; ordinary routing query parameters are preserved.
Responses are bounded to 2 MiB and public servers must honor `Accept-Encoding: identity`.
Tool discovery is bounded to 20 seconds, 500 tools and 1 MiB of validated definitions; schemas
cannot fetch external references. Setup and callback exchanges have 25-second deadlines, HTTP
requests have timeouts, and SSE reading ends on the matching JSON-RPC result. Authentication,
access denial, rate limits, temporary failures and protocol limitations remain distinct outcomes.

Decision: [Users add hosted MCP servers in Connectors](../adr/2026-10-21-users-add-hosted-mcp-servers-in-connectors.md).
Implementation specification and acceptance evidence: [.scratch/hosted-mcp/spec.md](../../.scratch/hosted-mcp/spec.md).
