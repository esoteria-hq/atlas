"""n8n and ActiveCampaign as `FakeMcpVendor` serves them at each rep's own address: an n8n instance
at the address its rep types, its sign-in server the instance itself (`/mcp-oauth/…`, as n8n's MCP
server registers clients there), and an ActiveCampaign account's MCP server at the address its
Settings, Developer page shows; and the names the engine's guard looks up (`DNS`), so a name can
point inside a private network as a real one can.

The engine's provider for such an app (`own_address_provider`) reaches every instance given
through one HTTP client, each request going to the fake at its host, behind the same guard the
real one has (`public_address.PublicOnly`), here looking names up in `DNS`."""

import socket
from collections.abc import Iterable

import httpx

from atlas.apps import app_named
from atlas.integrations.mcp_apps import oauth_app
from atlas.integrations.providers import Provider
from atlas.integrations.public_address import PublicOnly
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, Json, McpVendor, VendorUser

# Two reps' n8n: one on n8n's cloud, one self-hosted on its company's own domain.
N8N_ACME = "https://acme.app.n8n.cloud"
N8N_GLOBEX = "https://n8n.globex.com"
# An ActiveCampaign account's MCP server address, as its Settings, Developer page shows it
# (github.com/ActiveCampaign/activecampaign-plugin: https://<account>.activehosted.com/api/agents/
# mcp/http).
ACTIVECAMPAIGN_ACME = "https://acme.activehosted.com/api/agents/mcp/http"

# What each name answers when the engine's guard looks it up: the reps' own public hosts, a name
# pointing inside a private network, and one answering a public address and a loopback one.
DNS: dict[str, list[str]] = {
    "acme.app.n8n.cloud": ["34.149.71.12"],
    "n8n.globex.com": ["104.21.32.7", "2606:4700:3031::6815:2007"],
    "acme.activehosted.com": ["52.6.140.9"],
    "n8n.inside.acme.com": ["10.20.0.5"],
    "n8n.sneaky.example": ["34.149.71.13", "127.0.0.1"],
}


async def look_up(host: str, port: int) -> list[str]:
    """The addresses `host` answers in `DNS`; a name it doesn't hold isn't found."""
    if host not in DNS:
        raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
    return DNS[host]


def _nothing(user: VendorUser, credits: float) -> Json:
    return {}


def n8n_at(instance: str) -> McpVendor:
    """n8n's MCP server at `instance` (docs.n8n.io/connect/connect-to-n8n-mcp-server: its address
    ends in /mcp-server/http), its sign-in server the instance itself, registering public clients
    at `/mcp-oauth/register` (`.scratch/more-apps/research.md`); it asks no scopes and has no tool
    saying who is signed in."""
    return McpVendor(
        app="n8n",
        mcp_url=f"{instance}/mcp-server/http",
        resource=f"{instance}/mcp-server/http",
        metadata_at_path=True,
        issuer=instance,
        authorize_path="/mcp-oauth/authorize",
        token_path="/mcp-oauth/token",
        register_path="/mcp-oauth/register",
        revoke_path="/mcp-oauth/revoke",
        scopes=(),
        account_tool=None,
        account=_nothing,
    )


# The rep logs in to their own account and approves Atlas there (its Connect ChatGPT page:
# "Authentication: Leave as OAuth"); where its sign-in server answers isn't published, so this
# fake's is the account's own host.
ACTIVECAMPAIGN = McpVendor(
    app="activecampaign",
    mcp_url=ACTIVECAMPAIGN_ACME,
    resource=ACTIVECAMPAIGN_ACME,
    metadata_at_path=True,
    issuer="https://acme.activehosted.com",
    authorize_path="/oauth/authorize",
    token_path="/oauth/token",
    register_path="/oauth/register",
    revoke_path=None,
    scopes=(),
    account_tool=None,
    account=_nothing,
)


def _schema(**properties: str) -> Json:
    """An input schema of string properties, each with what it is."""
    return {
        "type": "object",
        "properties": {
            name: {"type": "string", "description": about} for name, about in properties.items()
        },
    }


def serve_n8n_tools(fake: FakeMcpVendor) -> None:
    """Some of the tools an n8n instance's MCP server lists (docs.n8n.io/connect/
    connect-to-n8n-mcp-server/mcp-server-tools-reference, 2026-10-12), in its words: the
    workflows made available in MCP searched and read, one run, one archived, and the
    credentials' names."""
    fake.add_tool(
        "search_workflows",
        {"data": [{"id": "wf_7", "name": "Enrich new leads", "active": True}], "count": 1},
        description="Search workflows with optional filters. Returns a preview of each workflow.",
        input_schema=_schema(query="Words in the workflow's name or description."),
    )
    fake.add_tool(
        "get_workflow_details",
        {"workflow": {"id": "wf_7", "name": "Enrich new leads", "nodes": 6}},
        description="Get detailed information about a workflow, including its trigger details.",
        input_schema=_schema(workflowId="The workflow's id."),
    )
    fake.add_tool(
        "execute_workflow",
        lambda arguments: {"executionId": "ex_311", "workflowId": arguments.get("workflowId")},
        description="Execute a workflow by ID. Returns the execution ID without waiting.",
        input_schema=_schema(workflowId="The workflow's id.", inputs="What the trigger takes."),
    )
    fake.add_tool(
        "archive_workflow",
        {},
        description="Archive a workflow by ID.",
        input_schema=_schema(workflowId="The workflow's id."),
    )
    fake.add_tool(
        "list_credentials",
        {"data": [{"id": "cr_1", "name": "Acme HubSpot", "type": "hubspotOAuth2Api"}]},
        description="List credentials the user can access, without secret data.",
    )


class _AtTheirHosts(httpx.AsyncBaseTransport):
    """Each request to the fake whose server or sign-in server is at its host."""

    def __init__(self, fakes: Iterable[FakeMcpVendor]) -> None:
        self._by_host = {
            httpx.URL(address).host: fake
            for fake in fakes
            for address in (fake.vendor.mcp_url, fake.vendor.issuer)
        }

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        fake = self._by_host.get(request.url.host)
        if fake is None:
            raise httpx.ConnectError(f"Nothing answers at {request.url.host}.", request=request)
        return await fake.handle_async_request(request)


def own_address_provider(app: str, fakes: Iterable[FakeMcpVendor]) -> Provider:
    """The engine's provider for `app`, reaching each of `fakes` at its own address through the
    guard every app at the rep's own address has, looking names up in `DNS`."""
    entry = app_named(app)
    assert entry is not None, f"the apps table has no {app}"
    guarded = PublicOnly(_AtTheirHosts(fakes), look_up=look_up)
    return Provider(oauth_app(entry), httpx.AsyncClient(transport=guarded))
