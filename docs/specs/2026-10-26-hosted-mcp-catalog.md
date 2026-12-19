# Additional hosted MCP connectors

Atlas ships 216 hosted MCP presets for 206 service entries missing from its existing connector
catalog. These reuse independent `custom_mcp` account slots and selected live tool contracts.
They are implemented catalog/setup integrations, not a claim that 206 real vendor accounts or
all product APIs have been exercised. See `.scratch/hosted-mcp-catalog/plan.md` for the exact
inclusions/exclusions and `triage.json` for all 478 source entries.

## Deployment and permissions

All new presets but Granola start switched off. `mcp.catalog` lists them with `offered: false` and a repair
reason; Connectors shows locked tiles. After vendor/deployment permission and an authenticated
account check, an Admin enables exact preset IDs in the profile's `config.yaml`:

```yaml
hosted_mcp:
  enabled: [render, sentry]
```

Granola alone starts switched on (docs/adr/2026-11-09-granola-starts-on.md; its catalog row says
`starts_on`): any user may connect it until an Admin lists it under `disabled:` instead.
`disabled:` is read only for a preset that starts on: listing one that starts off there is ignored
and leaves it off, as it already is.

```yaml
hosted_mcp:
  disabled: [granola]
```

This is a deployment switch, separate from user sign-in and the tool checkboxes. No wildcard
enables every preset. Unknown IDs do not enable another service. OAuth client-metadata-only
servers also need the deployed Atlas callback/client-description infrastructure; a local engine
cannot assume it. Bearer routes require the user's provider-issued credential in protected setup.
No another-product client IDs, private headers or OAuth clients are reused.

The engine blocks switched-off known endpoints even when entered manually, using equivalent
host/path spelling or added query parameters. Setup completion and existing connection dispatch
recheck the switch. Disabling hides selected capabilities and makes the saved account unavailable;
removal remains possible. Unknown paths on known catalog hosts require a reviewed catalog route.
Unrelated user-added public MCP servers retain the existing custom setup path.

## Setup, discovery and execution

`mcp.start` accepts optional `preset_id`; the engine binds it to its known endpoint/authentication.
Manual entry of a recognized endpoint receives the same identity and switch rules. The ID is
saved alongside each independent account and returned by `mcp.list`. Reconnect preserves URL,
service identity and unchanged selections. An older custom slot can adopt matching catalog
identity on reconnect without changing its connection ID or accepted routine sources.

Catalog presets complete setup automatically once sign-in or tool inspection succeeds, saving the server's default enabled tools so users do not face a raw tool checklist during enrollment; individual tools can be toggled or leveled in Manage › What Atlas can do. Custom non-catalog MCP endpoints keep the explicit tool review step before Connect.
OAuth metadata and consent URLs are validated as public addresses separately from MCP endpoint
availability. Credentials remain in trusted transport; OAuth refresh, reconnect and revocation
reuse existing code. Labels are user-provided, not independently verified account identity.
Use exposed identity/workspace tools when available and report gaps; MCP has no universal account
identity tool. Advertised scopes are possible permissions, not actual granted access.

Eligible chats, helpers, Compose and routines discover selected tools through `SearchAppActions`.
Service/preset names resolve to exact account slots; multiple accounts require a connection ID.
The shared engine enforces inherited source limits, disabled/changed contracts, Compose reads,
exact mutation review, current credential generations and uncertain-result handling. Existing
routines keep their accepted sources until updated. A new connection creates no monitoring, except
a Meeting-notes app (a preset naming `meeting_notes`, Granola today): Atlas checks it after an
outside meeting it didn't record, and `mcp.catalog`'s `checks_meeting_notes` lets its Connect
dialog, Manage drawer and the Connectors line say so.
Only MCP-exposed operations are available: this does not implement the vendor's entire REST API.

Every preset has a service reference in one of eight internal `using-hosted-mcp-*` skill packages.
Each discovered action can carry `usage_guide: {name, file_path}` only if that effective package
and member can be loaded. Instructions cover service purpose, authentication, account selection,
workflow, pagination, asynchronous status, rate refusals and result verification. Full bodies stay
on demand. The frontend exposes connection and tool controls, with no associated-skill UI.

## Evidence and limits

Public probes inspected 367 fixed HTTPS endpoints using initialization and authorization metadata,
without credentials, account authorization, client registration or business calls. Evidence is
`.scratch/hosted-mcp-catalog/endpoint-evidence.json`. OAuth metadata or anonymous initialization
establishes a candidate route, not successful authenticated tool execution. Bearer routes also use
the pinned manifest or official vendor documentation recorded in the audit.

A supplemental audit read 207 public OAuth issuer documents. Antimetal's advertised authorization
server returned a different issuer; its route is deferred pending a separately verified
authentication change. The final 216-route catalog excludes it. These checks did not register
clients or authorize accounts.

Excluded routes include existing providers and aliases, local/CLI/skills-only packages, another
app's hosted bridges, tenant placeholders, incompatible authentication/transport, documentation
servers and services requiring dedicated trading/payment/payroll policy. Partial multi-endpoint
services list their other routes separately in `triage.json`; the included subset does not imply
all endpoints or product features.

Focused API/registry tests, shared hosted-MCP regressions, desktop typechecking, existing renderer
tests and a disposable built UI verify implementation. Scripted provider evidence is separate
from live accounts; all newly shipped presets but Granola remain off until those deployment checks
occur.
