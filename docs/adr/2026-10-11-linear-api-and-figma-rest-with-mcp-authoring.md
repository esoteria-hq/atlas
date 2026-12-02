# Linear uses its API; Figma uses REST and approved MCP authoring

Status: accepted; API/REST and event implementation delivered, live setup pending.

Atlas reaches Linear through its official GraphQL API with per-rep OAuth and dedicated tools,
so operations and issue events fit its existing connection and routine infrastructure. Figma
REST OAuth covers file context, exports and comments; native design creation/editing uses
Figma's official remote MCP after Atlas obtains its own approved-client access. REST tokens,
MCP authorization and their capability states remain distinct. API-only Figma delivery cannot
be called complete native-authoring coverage, and another client's approval does not apply to Atlas.

## Considered options

- Linear MCP for all work: useful interactive tools, but it does not replace the dedicated event
  subscriptions and lifecycle needed here; the API gives Atlas explicit operation contracts.
- Figma REST alone: useful immediately, without general native canvas editing.
- A custom Figma plugin: a supported alternative, but requires an editor-bound plugin and a
  separate implementation/operating model. It is not the approved default.

This preserves the leaf-client/connections/tools boundaries in
`docs/adr/2026-10-09-connections-in-use-are-their-own-package.md` and narrows no existing provider
choice in `docs/adr/2026-10-10-campaign-tools-through-their-apis-apollo-through-its-mcp.md`.
Native Figma MCP remains gated on Atlas client approval.
