# Users add hosted MCP servers in Connectors

Atlas lets users add hosted MCP server URLs through its existing Connectors section,
extending built-in app choices without a per-app release or terminal setup. Atlas's existing
engine connects to servers hosted by their provider or customer; installing local MCP programs
and provisioning extra machines are outside this feature.

The first release uses public HTTPS Streamable HTTP tool connections with text/structured
results, automatic compatible browser OAuth, Bearer tokens or anonymous access. Users select
tools, keep independently named account connections and manage them in Connectors; later tool
additions stay disabled until enabled. Atlas interprets unfamiliar tools itself while retaining
existing scope, review and refusal rules. Generic mutations remain exact-reviewed under the
ordinary-write allowlist, rather than inheriting Hermes's trust policy or becoming automatic
edits because a server labels them read-only.

The approved specification and implementation slices are in `.scratch/hosted-mcp/`.
The implementation uses immutable credential generations, live contract reconciliation and the
existing task and reviewed-action receipt machinery. Compatibility and user behavior are described
in `docs/specs/2026-10-21-hosted-mcp-connectors.md`.
