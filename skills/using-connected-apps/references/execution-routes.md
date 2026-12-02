# Choose an executable route

Choose by the requested capability and available execution context. Neither API nor MCP nor CLI
is universally preferred. A workflow needs an implemented operation, a working runtime, the
correct authenticated account and an observable outcome. A skill only supplies instructions.

## Native tools and APIs

Use a native workflow when it owns retained state: campaign dispatch, document publication,
purchase follow-through or reconciliation. For additional operations discover the actual app,
Google/Microsoft or finance catalogue. Pass its exact arguments and let the existing transport
manage tokens, rate limits and receipts. A Google or Microsoft connection covers only the
products and resources its grant allows, not every vendor endpoint.

## Hosted MCP

Use the connected server's discovered and enabled tools with their original schemas. Preserve
the connection ID; tool names copied from another client can have a different prefix or refer
to an absent capability. Vendor MCP and Cursor-hosted bridges are different routes. A public
bridge URL in a source manifest does not grant Atlas access to that bridge.

## CLI and skill scripts

Use an already available, authenticated CLI through the offered terminal or a supported skill
helper when that route fits the request and task scope. Verify the program/version, execution
environment and account before running it. The user's laptop installation is not automatically
installed on Atlas's cloud computer. CLI wrappers around MCP often expose the same server tools;
they do not create a broader account grant. Developer CLI setup may be unrelated to the user's
requested account workflow.

An Atlas API connection does not automatically authenticate an arbitrary CLI. Do not extract its
tokens into shell commands, environment variables or model output. Missing client installation
or authentication is a real prerequisite; use an existing supported operation where possible,
or explain the exact missing runtime/account support. Sign-in uses the supported protected
handoff flow. Package dependency installation by RunSkillHelper stays in its existing task sandbox.
Do not install a CLI merely because an upstream skill mentions it.

## Browser and computer

Use offered browser/computer tools for a supported requested website workflow when that path is
appropriate. Preserve the same account/source constraints and applicable action review. Login
requires Take over and explicit Hand back. Never use another route to bypass a denied operation,
missing source acceptance or forbidden effect. Existing managed payment and credential paths
remain their owners; a browser step is not permission to expose a card or token to the model.

## Compatibility and completion

Atlas's generic custom MCP client supports hosted Streamable HTTP, not arbitrary stdio server
launches. A skill instructing npx/uvx to start a local MCP server needs a managed server runtime
that is not supplied by reading the document. Existing cloud terminal execution is a separate
capability and does not register a newly started program as a model tool.

Whichever route executes, retain native IDs, pagination/job handles, account and source evidence.
Distinguish prepared, pending, partial, completed and uncertain outcomes. Do not repeat an
uncertain send, enrollment, file publication or purchase to obtain a missing response.
