"""The finders and research apps of the apps table reached through their MCP servers, as
`FakeMcpVendor` serves them: Prospeo, RocketReach, Anymail Finder, Findymail, Lusha, LeadMagic,
Dropcontact, Bouncer, TheirStack, Store Leads and Explorium, which the rep signs in to, and
SignalHire, which takes the rep's key; where each answers and how, from each server's live
metadata (2026-10-12), and some of the tools each lists, described and answering as its
documentation says."""

from collections.abc import Callable
from datetime import timedelta

from tests.fakes.fake_mcp_vendor import FakeMcpVendor, Json, McpVendor, VendorUser


def _nobody(user: VendorUser, credits: float) -> Json:
    """The answer of an app whose tool saying who is signed in Atlas doesn't read: never asked."""
    return {}


# Prospeo's MCP server has no path; its resource metadata names the host itself and the host as its
# sign-in server, whose metadata, served there, names prod.prospeo.io as its issuer and its
# endpoints, a revocation endpoint among them.
PROSPEO = McpVendor(
    app="prospeo",
    mcp_url="https://mcp.prospeo.io",
    resource="https://mcp.prospeo.io",
    metadata_at_path=False,
    issuer="https://mcp.prospeo.io",
    named_issuer="https://prod.prospeo.io",
    authorize_path="https://prod.prospeo.io/api/v2/oauth/authorize",
    token_path="https://prod.prospeo.io/api/v2/oauth/token",
    register_path="https://prod.prospeo.io/api/v2/oauth/register",
    revoke_path="https://prod.prospeo.io/api/v2/oauth/revoke",
    scopes=("mcp",),
    account_tool=None,
    account=_nobody,
)

# RocketReach's resource metadata, only at its host's root, names the host as the resource and
# rocketreach.co as its sign-in server, which revokes.
ROCKETREACH = McpVendor(
    app="rocketreach",
    mcp_url="https://mcp.rocketreach.co/mcp",
    resource="https://mcp.rocketreach.co",
    metadata_at_path=False,
    issuer="https://rocketreach.co",
    authorize_path="/mcp-oauth/authorize",
    token_path="/mcp-oauth/token",
    register_path="/mcp-oauth/register",
    revoke_path="/mcp-oauth/revoke",
    scopes=("rocketreach:read",),
    account_tool=None,
    account=_nobody,
)

# Anymail Finder's sign-in server grants only codes, no refresh token: a connection lasts twelve
# months (help.anymailfinder.com), then the rep connects it again.
ANYMAILFINDER = McpVendor(
    app="anymailfinder",
    mcp_url="https://api.anymailfinder.com/mcp",
    resource="https://api.anymailfinder.com/mcp",
    metadata_at_path=True,
    issuer="https://api.anymailfinder.com",
    authorize_path="/oauth/authorize",
    token_path="/oauth/token",
    register_path="/oauth/register",
    revoke_path=None,
    scopes=("mcp",),
    account_tool=None,
    account=_nobody,
    refreshes=False,
    token_life=timedelta(days=365),
)

# Findymail's resource metadata, only at its host's root, names its address and app.findymail.com.
FINDYMAIL = McpVendor(
    app="findymail",
    mcp_url="https://mcp.findymail.com/mcp",
    resource="https://mcp.findymail.com/mcp",
    metadata_at_path=False,
    issuer="https://app.findymail.com",
    authorize_path="/oauth/authorize",
    token_path="/oauth/token",
    register_path="/oauth/register",
    revoke_path=None,
    scopes=("mcp:full",),
    account_tool=None,
    account=_nobody,
)

# TheirStack's resource metadata, only at its address's path, names the address itself as its
# sign-in server, whose metadata is at the well-known address with that path after it.
THEIRSTACK = McpVendor(
    app="theirstack",
    mcp_url="https://api.theirstack.com/mcp",
    resource="https://api.theirstack.com/mcp",
    metadata_at_path=True,
    metadata_at_root=False,
    issuer="https://api.theirstack.com/mcp",
    authorize_path="/authorize",
    token_path="/token",
    register_path="/register",
    revoke_path="/revoke",
    scopes=("openid", "email", "profile"),
    account_tool=None,
    account=_nobody,
    # Its sign-in server reads client descriptions too (2026-10-12); Atlas registers there.
    reads_descriptions=True,
)

STORELEADS = McpVendor(
    app="storeleads",
    mcp_url="https://storeleads.app/mcp",
    resource="https://storeleads.app/mcp",
    metadata_at_path=True,
    issuer="https://storeleads.app",
    authorize_path="/oauth2/authorize",
    token_path="/oauth2/token",
    register_path="/oauth2/register",
    revoke_path=None,
    scopes=("domains.read",),
    account_tool=None,
    account=_nobody,
)

# Lusha's MCP server is at its host's root (`/mcp` answers 404); its resource metadata, there, names
# the host and auth.lusha.com, which revokes.
LUSHA = McpVendor(
    app="lusha",
    mcp_url="https://mcp.lusha.com",
    resource="https://mcp.lusha.com",
    metadata_at_path=False,
    issuer="https://auth.lusha.com",
    authorize_path="/oauth-ui/authorize",
    token_path="/oauth/token",
    register_path="/oauth/register",
    revoke_path="/oauth/revoke",
    scopes=("mcp",),
    account_tool=None,
    account=_nobody,
)

# LeadMagic's resource metadata names its address and Clerk's server at clerk.leadmagic.io, which
# revokes, reads client descriptions too, and gives a refresh token only with `offline_access`.
LEADMAGIC = McpVendor(
    app="leadmagic",
    mcp_url="https://mcp.leadmagic.io/mcp",
    resource="https://mcp.leadmagic.io/mcp",
    metadata_at_path=True,
    issuer="https://clerk.leadmagic.io",
    authorize_path="/oauth/authorize",
    token_path="/oauth/token",
    register_path="/oauth/register",
    revoke_path="/oauth/token/revoke",
    scopes=("mcp_all", "offline_access"),
    account_tool=None,
    account=_nobody,
    reads_descriptions=True,
)

# Dropcontact's resource metadata, only at its address's path, names its host with a closing slash
# as its sign-in server, whose metadata names that same issuer, slash and all; it revokes nothing.
DROPCONTACT = McpVendor(
    app="dropcontact",
    mcp_url="https://mcp.dropcontact.com/mcp",
    resource="https://mcp.dropcontact.com/mcp",
    metadata_at_path=True,
    metadata_at_root=False,
    issuer="https://mcp.dropcontact.com/",
    authorize_path="https://mcp.dropcontact.com/authorize",
    token_path="https://mcp.dropcontact.com/token",
    register_path="https://mcp.dropcontact.com/register",
    revoke_path=None,
    scopes=("openid", "email", "offline_access"),
    account_tool=None,
    account=_nobody,
    reads_descriptions=True,
)

# Bouncer's resource metadata names its address and api.usebouncer.com, whose endpoints are under
# /mcp/oauth2 and which revokes; its one scope.
BOUNCER = McpVendor(
    app="bouncer",
    mcp_url="https://api.usebouncer.com/mcp",
    resource="https://api.usebouncer.com/mcp",
    metadata_at_path=True,
    issuer="https://api.usebouncer.com",
    authorize_path="/mcp/oauth2/authorize",
    token_path="/mcp/oauth2/token",
    register_path="/mcp/oauth2/register",
    revoke_path="/mcp/oauth2/revoke",
    scopes=("bouncer",),
    account_tool=None,
    account=_nobody,
)

# Explorium's server serves no resource metadata: its sign-in server is its own host, whose metadata
# names no scopes and its token endpoint as its revocation endpoint too.
EXPLORIUM = McpVendor(
    app="explorium",
    mcp_url="https://mcp-v2.explorium.ai/mcp",
    resource="https://mcp-v2.explorium.ai/mcp",
    metadata_at_path=False,
    metadata_at_root=False,
    issuer="https://mcp-v2.explorium.ai",
    authorize_path="/authorize",
    token_path="/token",
    register_path="/register",
    revoke_path="/token",
    scopes=(),
    account_tool=None,
    account=_nobody,
)

# SignalHire's server takes the rep's API key as its bearer; its resource metadata names Auth0's
# server, which only Claude's and ChatGPT's listings sign in at (docs.signalhire.com/mcp-server).
SIGNALHIRE = McpVendor(
    app="signalhire",
    mcp_url="https://mcp.signalhire.services/mcp",
    resource="https://mcp.signalhire.services/mcp",
    metadata_at_path=True,
    issuer="https://signalhire.eu.auth0.com",
    authorize_path="/authorize",
    token_path="/oauth/token",
    register_path=None,
    revoke_path=None,
    scopes=("mcp:access",),
    account_tool=None,
    account=_nobody,
    takes_keys=True,
)

PROSPECTING_VENDORS = (
    *(PROSPEO, ROCKETREACH, ANYMAILFINDER, FINDYMAIL, LUSHA, LEADMAGIC, DROPCONTACT, BOUNCER),
    *(SIGNALHIRE, THEIRSTACK, STORELEADS, EXPLORIUM),
)


def _schema(**properties: str) -> Json:
    """An input schema of string properties, each with what it is."""
    return {
        "type": "object",
        "properties": {
            name: {"type": "string", "description": about} for name, about in properties.items()
        },
    }


def serve_prospeo_tools(fake: FakeMcpVendor) -> None:
    """Some of Prospeo's eight tools (prospeo.io/api-docs/mcp, 2026-10-12): the account, which
    says the credits left, a free suggestion, and an enrichment and a search that spend them; each
    annotated read-only, as Prospeo's are."""
    read_only = {"readOnlyHint": True}
    fake.add_tool(
        "get_account_info",
        lambda _: {"success": True, "data": {"current_plan": "STARTER", "remaining_credits": 99}},
        description="Check your Prospeo account status: credits remaining, plan name.",
        annotations=read_only,
    )
    fake.add_tool(
        "search_suggestions",
        {"location_suggestions": ["Berlin, Germany"]},
        description="Resolve canonical filter values. Free: no credit cost.",
        input_schema=_schema(type="location, job_title, technology...", query="The words."),
        annotations=read_only,
    )
    fake.add_tool(
        "enrich_person",
        {"person": {"full_name": "Priya Shah", "email": {"email": "priya@acme.com"}}},
        description="Enrich a single person: their verified email and/or mobile.",
        input_schema={
            "type": "object",
            "properties": {
                "full_name": {"type": "string"},
                "company_website": {"type": "string"},
                "enrich_mobile": {"type": "boolean"},
            },
        },
        annotations=read_only,
    )
    fake.add_tool(
        "search_person",
        {"results": [{"person_id": "p1", "full_name": "Priya Shah"}]},
        description="Search Prospeo's professional database. Up to 25 results per page.",
        input_schema=_schema(filters="The filters.", page="The page."),
        annotations=read_only,
    )


def serve_theirstack_tools(fake: FakeMcpVendor) -> None:
    """Some of TheirStack's 60 tools (theirstack.com/en/docs/mcp/tools, 2026-10-12): the credit
    balance, a company search and a webhook that spend credits, a list read, and its subscription,
    invoice, team, list-delete and dataset tools, which Atlas never runs."""
    fake.add_tool(
        "get_billing_credit_balance",
        lambda _: {"api_credits": fake.credits, "ui_credits": 50, "used_api_credits": 120},
        description="Check your API credit balance.",
    )
    fake.add_tool(
        "search_companies",
        lambda arguments: {"data": [{"name": "Acme"}], "limit": arguments.get("limit")},
        description="Search companies by technographics, hiring signals, and firmographics.",
        input_schema={
            "type": "object",
            "properties": {
                "company_technology_slug_or": {"type": "array", "items": {"type": "string"}},
                "limit": {"type": "integer", "description": "Results per page. Default: 25"},
            },
        },
    )
    fake.add_tool(
        "create_webhook",
        {"id": 7, "is_active": True},
        description="Create a webhook on a saved search.",
        input_schema=_schema(search_id="The saved search.", url="Where events go."),
    )
    fake.add_tool(
        "get_company_lists",
        {"data": [{"id": 3, "name": "Target accounts"}]},
        description="List every company list on your team.",
    )
    for never in (
        "cancel_subscription",
        "cancel_billing_invoice",
        "add_member_to_team",
        "delete_company_list",
        "remove_companies_from_list",
        "get_datasets",
    ):
        fake.add_tool(never, {}, description=f"TheirStack's {never}.")


def serve_rocketreach_tools(fake: FakeMcpVendor) -> None:
    """Some of RocketReach's tools (docs.rocketreach.co/reference/mcp-tools, 2026-10-12): its free
    search and a lookup that spends credits, and its account, whose answer holds the account's raw
    API key."""
    fake.add_tool(
        "person_search",
        {"profiles": [{"id": 101, "name": "Ada Lovelace"}]},
        description="Search profiles by attributes. No credits consumed.",
        input_schema=_schema(query="The facets."),
    )
    fake.add_tool(
        "person_lookup",
        {"profile_id": 101, "status": "complete", "emails": [{"email": "ada@acme.com"}]},
        description="Look up contact information for a specific person.",
        input_schema=_schema(id="The profile's id."),
    )
    fake.add_tool(
        "account",
        {"email": "ada@acme.com", "api_key": "rr-secret-key", "lookup_credit_balance": 80},
        description="Retrieve your account: plan, credit balances and rate limits.",
    )


def serve_lusha_tools(fake: FakeMcpVendor) -> None:
    """Some of Lusha's 50 tools (docs.lusha.com/mcp/tools, 2026-10-12): its account's usage, which
    says the credits left, a free prospecting search and the enrichment of its results, which
    spends them, its arguments those of Lusha's API (docs.lusha.com/v2/prospecting)."""
    fake.add_tool(
        "account_usage",
        lambda _: {"credits": {"total": 3000, "used": 120, "remaining": fake.credits}},
        description="Check credit balance, rate-limit status, and plan info.",
    )
    fake.add_tool(
        "prospecting_contact_search",
        {"requestId": "req-1", "data": [{"contactId": "c-1", "name": "Priya Shah"}]},
        description="Search contacts by job title, seniority, location, department, and more.",
        input_schema=_schema(filters="The filters."),
    )
    fake.add_tool(
        "prospecting_contact_enrich",
        {"data": [{"id": "c-1", "phoneNumbers": [{"number": "+14155550101"}]}]},
        description="Enrich contacts by ID to reveal emails and phones (credits consumed).",
        input_schema={
            "type": "object",
            "properties": {
                "requestId": {"type": "string"},
                "contactIds": {"type": "array", "items": {"type": "string"}},
                "revealEmails": {"type": "boolean"},
                "revealPhones": {"type": "boolean"},
            },
        },
    )


def serve_explorium_tools(fake: FakeMcpVendor) -> None:
    """Some of Explorium's 11 tools (developers.explorium.ai/mcp-docs/v2/agentsource-mcp,
    2026-10-12): a free count of prospects and a fetch of them, which spends credits."""
    fake.add_tool(
        "fetch-prospects-statistics",
        {"total_results": 1250},
        description="Fetch aggregated insights into prospects by department and geography.",
        input_schema=_schema(filters="The filters."),
    )
    fake.add_tool(
        "fetch-prospects",
        {"data": [{"prospect_id": "p-1", "full_name": "Priya Shah"}]},
        description="Fetch employees from companies using detailed filters.",
        input_schema={
            "type": "object",
            "properties": {
                "filters": {"type": "object"},
                "size": {"type": "integer"},
                "page_size": {"type": "integer"},
            },
        },
    )


def serve_signalhire_tools(fake: FakeMcpVendor) -> None:
    """Some of SignalHire's 11 tools (docs.signalhire.com/mcp-server, 2026-10-12): its balance of
    contact credits (answering as its API's `GET /credits` does), its free search, and a contact
    reveal and a company read, which refuse to spend until called with `spend_credits_confirmed`
    true, then spend a credit."""
    confirm = {"spend_credits_confirmed": {"type": "boolean", "default": False}}
    fake.add_tool(
        "check_balance",
        lambda _: {"credits": fake.credits},
        description="Check your remaining Contact Credits.",
    )
    fake.add_tool(
        "search_candidates_query",
        lambda arguments: {
            "items": [{"uid": "u-1", "fullName": "Priya Shah"}],
            "size": arguments.get("size"),
        },
        description="Search candidates by title, company and location. Uses the daily search"
        " quota, no contact credits.",
        input_schema={
            "type": "object",
            "properties": {
                "full_name": {"type": "string"},
                "current_company": {"type": "string"},
                "size": {"type": "integer", "default": 10, "maximum": 100},
            },
        },
    )
    for tool, answer, about, properties in (
        (
            "retrieve_person_profile",
            {"items": [{"uid": "u-1", "contacts": [{"type": "email", "value": "priya@acme.com"}]}]},
            "Reveal contacts: 1 Contact Credit per successful match.",
            {"items": {"type": "array", "items": {"type": "string"}}},
        ),
        (
            "get_company_info",
            {"company": {"id": "c-9", "name": "Acme", "headcount": 120}},
            "Full company details: 1 Company Credit.",
            {"company_id": {"type": "string"}},
        ),
    ):
        fake.add_tool(
            tool,
            _confirmed(answer),
            description=about,
            input_schema={"type": "object", "properties": {**properties, **confirm}},
        )


def _confirmed(answer: Json) -> Callable[[Json], Json | str]:
    """A paid SignalHire tool's answer: `answer` once called with `spend_credits_confirmed` true,
    else its ask for permission, as its server words it."""

    def answered(arguments: Json) -> Json | str:
        if arguments.get("spend_credits_confirmed") is True:
            return answer
        return (
            "This spends credits. Ask the user, then call again with spend_credits_confirmed=true."
        )

    return answered
