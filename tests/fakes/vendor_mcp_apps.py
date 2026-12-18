"""The MCP servers and sign-in servers of the apps switched on among the 13 reached through their
own MCP servers, as `FakeMcpVendor` serves them: where they answer and how their metadata is laid
out, from each vendor's live metadata, and some
of each one's tools, from its documentation there."""

from tests.fakes.fake_mcp_vendor import FakeMcpVendor, Json, McpVendor, VendorUser


def _nobody(user: VendorUser, credits: float) -> Json:
    return {}


# Atlassian's v2 server, asked for its whole tool list: its resource's metadata only at its path,
# naming auth.atlassian.com's issuer with a path of its own, whose endpoints sit at the host's
# root but registration's at the issuer's path.
ATLASSIAN = McpVendor(
    app="atlassian",
    mcp_url="https://mcp.atlassian.com/v2/mcp?tools=all",
    resource="https://mcp.atlassian.com/v2/mcp",
    metadata_at_path=True,
    metadata_at_root=False,
    issuer="https://auth.atlassian.com/VCeDsk8ZHncYF1g234fKtc4lNipbBhu3",
    authorize_path="https://auth.atlassian.com/authorize",
    token_path="https://auth.atlassian.com/oauth/token",
    register_path="/dcr/register",
    revoke_path="https://auth.atlassian.com/oauth/revoke",
    scopes=("read:me", "read:account", "offline_access", "read:jira:agent-interface"),
    account_tool=None,
    account=_nobody,
)

# Esoteria's MCP app in Asana's developer console, as the key file holds it in tests.
ASANA_CLIENT = ("asana-esoteria-client", "asana-esoteria-secret")

# Asana's V2 server: its resource's metadata at its path, naming app.asana.com, which registers
# no clients; Atlas signs in as Esoteria's app there.
ASANA = McpVendor(
    app="asana",
    mcp_url="https://mcp.asana.com/v2/mcp",
    resource="https://mcp.asana.com/v2/mcp",
    metadata_at_path=True,
    metadata_at_root=False,
    issuer="https://app.asana.com",
    authorize_path="/-/oauth_authorize",
    token_path="/-/oauth_token",
    register_path=None,
    revoke_path="/-/oauth_revoke",
    scopes=(),
    account_tool=None,
    account=_nobody,
    esoterias_client=ASANA_CLIENT,
)

# monday's server: its sign-in server auth.monday.com with the issuer's path `/mcp`, its endpoints
# elsewhere on that host.
MONDAY = McpVendor(
    app="monday",
    mcp_url="https://mcp.monday.com/mcp",
    resource="https://mcp.monday.com/mcp",
    metadata_at_path=True,
    issuer="https://auth.monday.com/mcp",
    authorize_path="https://auth.monday.com/oauth2/authorize",
    token_path="https://auth.monday.com/oauth_ms/oauth/token",
    register_path="https://auth.monday.com/oauth_ms/oauth/register",
    revoke_path="https://auth.monday.com/oauth_ms/oauth/revoke",
    scopes=(),
    account_tool=None,
    account=_nobody,
)

# ClickUp's server is its own sign-in server, which grants no refresh and revokes nothing.
CLICKUP = McpVendor(
    app="clickup",
    mcp_url="https://mcp.clickup.com/mcp",
    resource="https://mcp.clickup.com/mcp",
    metadata_at_path=True,
    issuer="https://mcp.clickup.com",
    authorize_path="/oauth/authorize",
    token_path="/oauth/token",
    register_path="/oauth/register",
    revoke_path=None,
    scopes=("read", "write"),
    account_tool=None,
    account=_nobody,
    refreshes=False,
)


def _todoist_user(user: VendorUser, credits: float) -> Json:
    """As Todoist's `user-info` answers (Doist/todoist-mcp's output schema)."""
    return {
        "type": "user_info",
        "userId": f"td-{user.team}",
        "fullName": user.name,
        "email": user.email,
        "timezone": "Europe/London",
        "plan": "Todoist Pro",
    }


# Todoist's server at ai.todoist.net, signing in at todoist.com, which revokes.
TODOIST = McpVendor(
    app="todoist",
    mcp_url="https://ai.todoist.net/mcp",
    resource="https://ai.todoist.net/mcp",
    metadata_at_path=True,
    issuer="https://todoist.com",
    authorize_path="/oauth/authorize",
    token_path="/oauth/access_token",
    register_path="/oauth/register",
    revoke_path="/api/v1/revoke",
    scopes=("data:read_write",),
    account_tool="user-info",
    account=_todoist_user,
)

# Airtable's server names its host as the resource, and an issuer with a path.
AIRTABLE = McpVendor(
    app="airtable",
    mcp_url="https://mcp.airtable.com/mcp",
    resource="https://mcp.airtable.com",
    metadata_at_path=True,
    issuer="https://airtable.com/oauth2/v1",
    authorize_path="/authorize",
    token_path="/token",
    register_path="/register",
    revoke_path=None,
    scopes=("data.records:read", "data.records:write", "schema.bases:read"),
    account_tool=None,
    account=_nobody,
)

# Calendly's server at its host's root, naming itself with a closing slash, as calendly.com names
# itself too.
CALENDLY = McpVendor(
    app="calendly",
    mcp_url="https://mcp.calendly.com",
    resource="https://mcp.calendly.com/",
    metadata_at_path=False,
    issuer="https://calendly.com",
    named_issuer="https://calendly.com/",
    authorize_path="/oauth/authorize",
    token_path="/oauth/token",
    register_path="/oauth/register",
    revoke_path=None,
    scopes=(),
    account_tool=None,
    account=_nobody,
)

# Esoteria's app in Dropbox's App Console, as the key file holds it in tests.
DROPBOX_CLIENT = ("dropbox-esoteria-client", "dropbox-esoteria-secret")

# Dropbox's server: its resource's metadata at its path, naming www.dropbox.com, which registers
# only the clients it trusts, so Atlas signs in as Esoteria's app; its token and revocation
# endpoints on api.dropboxapi.com, a refresh token only for a sign-in asking
# `token_access_type=offline`, and signing out by the access token as bearer.
DROPBOX = McpVendor(
    app="dropbox",
    mcp_url="https://mcp.dropbox.com/mcp",
    resource="https://mcp.dropbox.com/mcp",
    metadata_at_path=True,
    metadata_at_root=False,
    issuer="https://www.dropbox.com",
    authorize_path="/oauth2/authorize",
    token_path="https://api.dropboxapi.com/oauth2/token",
    register_path=None,
    revoke_path="https://api.dropboxapi.com/2/auth/token/revoke",
    scopes=("account_info.read", "files.metadata.read", "files.content.read"),
    account_tool=None,
    account=_nobody,
    esoterias_client=DROPBOX_CLIENT,
    refresh_asked=("token_access_type", "offline"),
    revokes_by_bearer=True,
)

# Esoteria's app in Canva's Developer Portal, as the key file holds it in tests.
CANVA_CLIENT = ("canva-esoteria-client", "canva-esoteria-secret")

# Canva's server for Developer Portal clients: its resource's metadata only at its path, naming
# www.canva.com, which registers no clients, so Atlas signs in as Esoteria's app; its token
# endpoint on api.canva.com, and no revocation endpoint in its metadata.
CANVA = McpVendor(
    app="canva",
    mcp_url="https://api.canva.com/connect/v1/mcp",
    resource="https://api.canva.com/connect/v1/mcp",
    metadata_at_path=True,
    metadata_at_root=False,
    issuer="https://www.canva.com",
    authorize_path="/api/oauth/authorize",
    token_path="https://api.canva.com/auth/v1/oauth/token",
    register_path=None,
    revoke_path=None,
    scopes=(
        *("profile:read", "design:meta:read", "design:content:write", "design:content:read"),
        *("folder:read", "folder:write", "brandtemplate:content:read", "brandtemplate:meta:read"),
        *("brandtemplate:content:write", "comment:write", "comment:read", "asset:read"),
        *("asset:write", "brandkit:read", "help:answers:read", "help:answers:write"),
    ),
    account_tool=None,
    account=_nobody,
    esoterias_client=CANVA_CLIENT,
)

# Gamma's server names its host as the resource, its metadata only at the host's root.
GAMMA = McpVendor(
    app="gamma",
    mcp_url="https://mcp.gamma.app/mcp",
    resource="https://mcp.gamma.app",
    metadata_at_path=False,
    issuer="https://auth.gamma.app",
    authorize_path="/oauth/authorize",
    token_path="/oauth/token",
    register_path="/oauth/register",
    revoke_path=None,
    scopes=("generate", "gamma:read"),
    account_tool=None,
    account=_nobody,
)

# Miro's server at its host's root, its own sign-in server, naming both with a closing slash; it
# takes only clients with a secret, so its registration gives one.
MIRO = McpVendor(
    app="miro",
    mcp_url="https://mcp.miro.com/",
    resource="https://mcp.miro.com/",
    metadata_at_path=False,
    issuer="https://mcp.miro.com",
    named_issuer="https://mcp.miro.com/",
    authorize_path="/authorize",
    token_path="/token",
    register_path="/register",
    revoke_path=None,
    scopes=("boards:read", "boards:write"),
    account_tool=None,
    account=_nobody,
    gives_secrets=True,
)

# Fireflies' MCP server at api.fireflies.ai/mcp, asking profile and email scopes.
FIREFLIES = McpVendor(
    app="fireflies",
    mcp_url="https://api.fireflies.ai/mcp",
    resource="https://api.fireflies.ai/mcp",
    metadata_at_path=False,
    issuer="https://api.fireflies.ai",
    authorize_path="/oauth/authorize",
    token_path="/oauth/token",
    register_path="/oauth/register",
    revoke_path=None,
    scopes=("profile", "email"),
    account_tool=None,
    account=_nobody,
)

VENDOR_MCP_VENDORS = (
    *(
        ATLASSIAN,
        ASANA,
        MONDAY,
        CLICKUP,
        TODOIST,
        AIRTABLE,
        CALENDLY,
        FIREFLIES,
        DROPBOX,
        GAMMA,
        CANVA,
    ),
    MIRO,
)


def _schema(properties: Json, required: tuple[str, ...] = ()) -> Json:
    return {"type": "object", "properties": properties, "required": list(required)}


def serve_gamma_tools(fake: FakeMcpVendor) -> None:
    """Some of Gamma's tools (developers.gamma.app/mcp/mcp-tools-reference.md): its
    generate, whose `sharingOptions` email the deck to whoever they name, and a read."""
    fake.add_tool(
        "generate",
        {"generationId": "gen_7", "status": "pending"},
        description="Generate a gamma from text. Generations charge credits.",
        input_schema=_schema(
            {
                "inputText": {"type": "string"},
                "numCards": {"type": "integer"},
                "sharingOptions": {
                    "type": "object",
                    "properties": {
                        "externalAccess": {"type": "string"},
                        "emailOptions": {"type": "object"},
                    },
                },
            },
            ("inputText",),
        ),
    )
    fake.add_tool(
        "search_gammas",
        {"gammas": [{"id": "g_1", "title": "Acme pilot"}]},
        description="Search your gammas by title.",
        input_schema=_schema({"query": {"type": "string"}}, ("query",)),
    )
