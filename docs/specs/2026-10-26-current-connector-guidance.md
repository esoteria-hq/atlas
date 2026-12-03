# Current connector guidance

Superseded where it names Projects by [One home folder on the cloud computer](../adr/2026-10-31-one-home-folder-on-the-cloud-computer.md): Projects are dropped, and every task shares one home folder.

The complete API/MCP wiring inventory is `.scratch/connector-wiring-audit/inventory.md` and
`inventory.json`. It covers 69 current built-in tiles, 13 legacy-disabled definitions and
206 additional hosted services across 216 routes. Native definitions use their actual runtime
transport; the shared `SearchAppActions`/`RunAppAction` names cover both API and MCP operations.

Each legacy-disabled provider also has a guide that states its disabled status and prepared
route. Those instructions do not make the provider connectable or discoverable for execution.
Finance defaults and hosted deployment switches retain their existing behavior. Hosted possible
scope lists remain informational, not a request for all advertised permissions.

Sales guides distinguish scoped requested vendor-credit research from sending, enrollment that
can send and campaign launches, which retain exact action review. Google and Microsoft guides
name `SearchConnectedFiles`, `ReadConnectedFile` and `connected_file_save` explicitly.

Every built-in connector has an internal `using-<provider>` package. Underscores in provider IDs
become hyphens in guide names (`x_official` → `using-x-official`). Each package describes its
implemented route, supported work, account selection, limits and repair, with task procedures in
`references/workflows.md`. `using-connected-apps` holds shared account, pagination, credit,
permission and outcome instructions; `using-custom-mcp` covers user-added hosted servers.

Guides load through the existing skill registry on demand in chat, helpers, Compose and routines.
They do not install software, start monitoring, authorize another source or grant capabilities.
Native tools retain their workflow/account semantics. Additional app operations use
`SearchAppActions`/`RunAppAction`, Google/Microsoft use their provider method catalogues, and
finance uses `ListFinanceActions`/`RunFinanceRead` plus the applicable reviewed change/purchase path.

Discovery returns `usage_guide` and/or `usage_guides` to the model. Links consider effective
Project/personal/bundled precedence, enabled state, package validity, required tools and logical
name ambiguity. An invalid personal override cannot silently fall back to a bundled guide.
Changing guide availability does not change tool availability or execution permission.

Guide loading remains a model decision. Shared instructions direct Atlas to load the relevant
enabled provider guide before dependent operations, pagination/batching, credit-bearing work,
asynchronous jobs, changes with prerequisites and uncertain-result recovery. Relevant workflow
references load when their procedure applies. Simple self-contained reads may proceed from
their tool contract; instructions already in context are reused. No runtime gate forces a
guide load or injects its body. The prompt-version lifecycle gives retained conversations this
guidance at their next run. Missing instructions do not create or remove operation authority.

`evals/connector_guides/` compares the previous general Skills paragraph with this guidance
through real model decisions and synthetic provider HTTP. Guide selection and known workflow
outcomes are separate checks; scripted tests validate the evaluator only. Model-specific live
results and limitations live beside the evaluator. Automatic-loading exceptions require
evidence of a specific failure and remain outside this implementation.

Custom MCP connections participate in discovery hints and the per-run capability line, including
their selected-tool count and reconnect state. User labels remain labels, not verified account
identities. Existing accepted-source and inherited account limits apply before these hints.

Built-in app action lists retain their hourly refresh while a connection is unchanged.
Reconnecting the account invalidates its cached list, so newly available functions can be
discovered immediately rather than waiting for the previous list to expire.

The desktop exposes no skill list, associated-skill setting or skill toggle. Skill changes use
existing engine interfaces and current metadata; frozen conversation instruction prefixes stay
unchanged.

## Execution routes and limitations

Keep functioning API and MCP routes. A vendor skill's CLI command or product-specific tool
name must be translated to an actual available operation, not executed by assumption. Atlas can
run supported task scripts and terminal commands on its cloud computer, but installing and
authenticating a new CLI or launching a generic stdio MCP server is not supplied by these guides.

Figma supports REST reads, exports and comments, not native editing. Mercury, Expensify and Navan
retain read-only Atlas catalogues. Finance switches, vendor plan/scope restrictions, resource
sharing, selected repositories, on-demand providers and routine source acceptance remain intact.
Source catalogues can include developer setup, payments, administration or unsupported authoring;
these are not advertised as newly executable workflows.

Instructions are Atlas-authored against implemented interfaces. Vendors' public catalogs and a local
Hermes checkout were design/research inputs; original vendor scripts, tool names and setup flows
were not imported into runtime. Existing third-party workflow packages retain their attribution.

## Verification

`tests/api/test_ws_connector_guides.py` checks complete built-in guide coverage, native/method/
finance discovery and disabled guide behavior through engine tools. `tests/tools/test_connector_guides.py`
loads every provider package through registry dispatch for the four general execution surfaces
and checks that loading instructions adds no tool authority. Hosted MCP API tests check selected
connections, live contracts, disabled tools and existing source/Compose/review boundaries.
Provider transport suites remain the authority for each connector's operations. Scripted tests
do not establish live vendor grants or prove full upstream-product capability parity.
