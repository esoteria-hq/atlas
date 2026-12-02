"""Each app's MCP server and sign-in server as `FakeMcpVendor` serves them: where they answer, how
their metadata is laid out, and what the tool saying who is signed in answers, from each vendor's
live metadata and documentation (`.scratch/more-apps/research.md`)."""

from tests.fakes.fake_mcp_vendor import FakeMcpVendor, Json, McpVendor, VendorUser


def _hunter_account(user: VendorUser, credits: float) -> Json:
    """As Hunter's `GET /v2/account` answers (hunter.io/openapi.json, 2026-10-11): the user and
    their plan, and the `credits` left, wrapped in `data`; its team's id is a number."""
    first, _, last = user.name.partition(" ")
    return {
        "data": {
            "first_name": first or None,
            "last_name": last or None,
            "email": user.email,
            "plan_name": "Growth",
            "plan_level": 2,
            "reset_date": "2026-11-01",
            "team_id": int(user.team),
            "requests": {
                "credits": {"used": 120, "available": credits},
                "searches": {"used": 40, "available": 960},
                "verifications": {"used": 80, "available": 1920},
            },
        }
    }


# Hunter's live metadata (2026-10-11): its protected-resource metadata only at the host's root,
# naming the host itself as the resource and hunter.io as the authorization server, which registers
# public clients and revokes nothing.
HUNTER = McpVendor(
    app="hunter",
    mcp_url="https://mcp.hunter.io/mcp",
    resource="https://mcp.hunter.io",
    metadata_at_path=False,
    issuer="https://hunter.io",
    authorize_path="/oauth/authorize",
    token_path="/oauth/token",
    register_path="/oauth/register",
    revoke_path=None,
    scopes=("read", "write"),
    account_tool="Get-Account-Details",
    account=_hunter_account,
)


def _hunter_leads_lists(arguments: Json) -> Json:
    """As Hunter's `GET /v2/leads_lists` answers: the lists, a page at a time."""
    lists = [
        {"id": 1, "name": "Acme accounts", "leads_count": 42},
        {"id": 2, "name": "Berlin founders", "leads_count": 7},
    ]
    return {"data": {"leads_lists": lists[: int(arguments.get("limit", 20))]}, "meta": {"total": 2}}


def _schema(**properties: str) -> Json:
    """An input schema of string properties, each with what it is."""
    return {
        "type": "object",
        "properties": {
            name: {"type": "string", "description": about} for name, about in properties.items()
        },
    }


def serve_hunter_tools(fake: FakeMcpVendor) -> None:
    """Some of the tools Hunter's MCP server lists (about 100, covering its whole API), named as
    old Atlas found them and described in Hunter's API reference's words (hunter.io/openapi.json,
    2026-10-11): free reads, finders that spend credits, a lead write, a sequence start, a lead
    delete and the push to the rep's CRM."""
    fake.add_tool(
        "Get-Account-Details",
        # The server answers it for whoever signed in (`HUNTER.account`), never with this.
        {},
        description=(
            "Get your Hunter account: your plan, and the credits, searches and verifications you"
            " used and have left this month."
        ),
    )
    fake.add_tool(
        "List-Leads-Lists",
        _hunter_leads_lists,
        description=(
            "List all the leads lists of your Hunter account, with how many leads each holds."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "How many lists to return (max 100)."},
                "offset": {"type": "integer"},
            },
        },
        annotations={"readOnlyHint": True},
    )
    fake.add_tool(
        "Get-Leads-List",
        {"data": {"id": 1, "name": "Acme accounts", "leads": []}},
        description="Get one leads list of your Hunter account and the leads it holds.",
        input_schema=_schema(id="The leads list's id."),
    )
    fake.add_tool(
        "List-Leads",
        {"data": {"leads": [{"id": 9, "email": "anna@werk1.de"}]}},
        description="List the leads saved in your Hunter account, optionally in one leads list.",
        input_schema=_schema(leads_list_id="Only the leads of this list.", email="A lead's email."),
    )
    fake.add_tool(
        "Email-Count",
        {"data": {"total": 81, "personal_emails": 3, "generic_emails": 5}},
        description="Count how many email addresses Hunter has for a domain. This is free.",
        input_schema=_schema(domain="The domain, such as stripe.com."),
    )
    fake.add_tool(
        "Domain-Search",
        {"data": {"emails": [{"value": "priya@acme.com"}]}},
        description="Find all the email addresses Hunter has for a domain, with their sources.",
        input_schema=_schema(domain="The domain, such as acme.com.", limit="At most 10."),
        # Hunter charges a credit a search for this, whatever its annotation says.
        annotations={"readOnlyHint": True},
    )
    fake.add_tool(
        "Email-Finder",
        {"data": {"email": "priya@acme.com", "score": 97}},
        description="Find the most likely email address of a person from their name and domain.",
        input_schema=_schema(domain="Their company's domain.", full_name="Their full name."),
    )
    fake.add_tool(
        "Create-Lead",
        {"data": {"id": 10}},
        description="Save a new lead in your Hunter account, optionally in a leads list.",
        input_schema=_schema(email="The lead's email.", leads_list_id="The list to save it in."),
    )
    fake.add_tool(
        "Start-Sequence",
        {"data": {"started": True}},
        description="Start sending a sequence to its recipients.",
        input_schema=_schema(id="The sequence's id."),
    )
    fake.add_tool(
        "Delete-Lead",
        {"data": {}},
        description="Delete a lead from your Hunter account.",
        input_schema=_schema(id="The lead's id."),
    )
    fake.add_tool(
        "Push-Leads-To-CRM",
        {"data": {"pushed": 2}},
        description=(
            "Push leads from Hunter into your connected CRM, such as HubSpot or Salesforce."
        ),
        input_schema=_schema(leads_list_id="The leads list to push.", app="The connected app."),
    )


def _nobody(user: VendorUser, credits: float) -> Json:
    """The answer of an app with no tool saying who is signed in: never asked for."""
    return {}


# Attio's live metadata (2026-10-12): its resource's metadata at its address's path and its host's
# root, naming the address and app.attio.com, an OpenID server that registers public clients and
# revokes nothing. Its `whoami` answers in TOON, so Atlas reads no account from it.
ATTIO = McpVendor(
    app="attio",
    mcp_url="https://mcp.attio.com/mcp",
    resource="https://mcp.attio.com/mcp",
    metadata_at_path=True,
    issuer="https://app.attio.com",
    authorize_path="/oidc/authorize",
    token_path="/oidc/token",
    register_path="/oauth/register",
    revoke_path=None,
    scopes=("mcp", "offline_access", "openid"),
    account_tool=None,
    account=_nobody,
)

# Close's live metadata (2026-10-12): its sign-in server api.close.com, whose consent page is on
# app.close.com and which revokes; three levels of access, each including the one before.
CLOSE = McpVendor(
    app="close",
    mcp_url="https://mcp.close.com/mcp",
    resource="https://mcp.close.com/mcp",
    metadata_at_path=True,
    issuer="https://api.close.com",
    authorize_path="https://app.close.com/oauth2/authorize/",
    token_path="/oauth2/token/",
    register_path="/oauth2/register/",
    revoke_path="/oauth2/revoke/",
    scopes=("mcp.read", "mcp.write_destructive", "mcp.write_safe", "offline_access"),
    account_tool=None,
    account=_nobody,
)


def _folk_current_user(user: VendorUser, credits: float) -> Json:
    """As folk's `folk_get_current_user` answers (developer.folk.app/mcp/tools, 2026-10-12: the
    user's id, email and fullName), wrapped in `data` as folk's `GET /v1/users/me` is: one id per
    workspace user."""
    return {
        "data": {
            "id": f"usr_{user.team}_{user.email.partition('@')[0]}",
            "fullName": user.name,
            "email": user.email,
        }
    }


# folk's live metadata (2026-10-12): its sign-in server Stytch's, at api.stytch.folk.app, whose
# consent page is on app.folk.app and which revokes nothing; its resource names no scopes.
FOLK = McpVendor(
    app="folk",
    mcp_url="https://mcp.folk.app/mcp",
    resource="https://mcp.folk.app/mcp",
    metadata_at_path=True,
    issuer="https://api.stytch.folk.app",
    authorize_path="https://app.folk.app/oauth/authorize",
    token_path="/v1/oauth2/token",
    register_path="/v1/oauth2/register",
    revoke_path=None,
    scopes=("openid", "profile", "email", "phone", "offline_access"),
    account_tool="folk_get_current_user",
    account=_folk_current_user,
)

# Streak's live metadata (2026-10-12): its resource's metadata only at its address's path, naming
# the address itself as its sign-in server, whose metadata is at the well-known address with that
# path after it and whose endpoints are on api.streak.com; no scopes.
STREAK = McpVendor(
    app="streak",
    mcp_url="https://api.streak.com/mcp",
    resource="https://api.streak.com/mcp",
    metadata_at_path=True,
    metadata_at_root=False,
    issuer="https://api.streak.com/mcp",
    authorize_path="https://api.streak.com/oauth2/start",
    token_path="https://api.streak.com/oauth2/token",
    register_path="https://api.streak.com/oauth2/register",
    revoke_path=None,
    scopes=(),
    account_tool=None,
    account=_nobody,
)


# Affinity's live metadata (2026-10-12): its resource's metadata only at its address's path (its
# host's root asks for a key), naming login.affinity.co, which registers no clients but reads a
# client's description from the address that is its id, and revokes nothing.
AFFINITY = McpVendor(
    app="affinity",
    mcp_url="https://mcp.affinity.co/mcp",
    resource="https://mcp.affinity.co/mcp",
    metadata_at_path=True,
    metadata_at_root=False,
    issuer="https://login.affinity.co",
    authorize_path="/auth/oauth2/authorize",
    token_path="/auth/oauth2/token",
    register_path=None,
    revoke_path=None,
    scopes=("mcp", "mcp.read", "offline_access"),
    account_tool=None,
    account=_nobody,
    reads_descriptions=True,
)

# Day.ai's live metadata (2026-10-12): its resource's metadata at its address's path and its host's
# root, naming day.ai, which registers clients but gives each a secret its token endpoint asks for
# (`client_secret_post` only, as its SDK's sign-in sends it), and revokes; its one scope.
DAYAI = McpVendor(
    app="dayai",
    mcp_url="https://day.ai/api/mcp",
    resource="https://day.ai/api/mcp",
    metadata_at_path=True,
    issuer="https://day.ai",
    authorize_path="/integrations/authorize",
    token_path="/api/oauth",
    register_path="/api/oauth/register",
    revoke_path="/api/oauth/revoke",
    scopes=("assistant:*:use",),
    account_tool=None,
    account=_nobody,
    gives_secrets=True,
)


def serve_attio_tools(fake: FakeMcpVendor) -> None:
    """Some of the tools Attio's MCP server lists (42, docs.attio.com/mcp/overview, 2026-10-12),
    answering in TOON as Attio's do: who is signed in, a search, a note added, and a merge and a
    delete Atlas never runs."""
    fake.add_tool(
        "whoami",
        "workspace_member:\n  name: Priya Rao\n  email_address: priya@acme.com\n"
        "workspace:\n  name: Acme",
        description="Returns the current user's identity and workspace membership.",
    )
    fake.add_tool(
        "search-records",
        "records[1]{record_id,name}:\n  rec_42,Priya Rao",
        description="Full-text search across records by name, email, domain or attributes.",
        input_schema=_schema(query="The words to search for.", object="Such as people."),
    )
    fake.add_tool(
        "create-note",
        lambda arguments: (
            f"note:\n  note_id: note_7\n  parent_record_id: {arguments.get('parent_record_id')}"
            f"\n  title: {arguments.get('title')}"
        ),
        description="Creates a note attached to a record.",
        input_schema=_schema(
            parent_object="Such as people.",
            parent_record_id="The record's id.",
            title="The note's title.",
            content="The note, in Markdown.",
        ),
    )
    fake.add_tool(
        "merge-records",
        "record_id: rec_99",
        description="Merges two records of the same object into one new record.",
    )
    fake.add_tool("delete-task", "deleted: true", description="Deletes a task.")


def serve_close_tools(fake: FakeMcpVendor) -> None:
    """Some of the tools Close's MCP server lists at its destructive level (developer.close.com/
    mcp/tools, 2026-10-12): an opportunity read and updated, its delete, and the org's users."""
    fake.add_tool(
        "fetch_opportunity",
        {"id": "oppo_1", "lead_name": "Acme", "status_label": "Demo", "value": 1200000},
        description="Get an opportunity.",
        input_schema=_schema(opportunity_id="The opportunity's id."),
    )
    fake.add_tool(
        "update_opportunity",
        lambda arguments: {"id": arguments.get("opportunity_id"), "status_label": "Negotiation"},
        description="Update an opportunity.",
        input_schema=_schema(opportunity_id="The opportunity's id.", status_id="Its new status."),
    )
    fake.add_tool(
        "delete_opportunity",
        {},
        description="Permanently delete an opportunity.",
        input_schema=_schema(opportunity_id="The opportunity's id."),
    )
    fake.add_tool("org_users", {"data": []}, description="List active users in the organization.")


def serve_dayai_tools(fake: FakeMcpVendor) -> None:
    """Some of the tools Day.ai's MCP server lists (github.com/day-ai/day-ai-sdk TOOLS.md,
    2026-10-12): its campaigns, a campaign's drafting started for all its members (its launch),
    and an email sent on the rep's request, which some of its plans have."""
    fake.add_tool(
        "list_campaigns",
        {"campaigns": [{"id": "camp-7", "title": "Q4 expansion"}]},
        description="List campaigns in the workspace with their IDs and titles.",
    )
    fake.add_tool(
        "draft_campaign_outreach",
        {"status": "drafting", "members": 40},
        description="Trigger bulk AI email drafting for all undrafted members of a campaign.",
        input_schema=_schema(campaignId="The UUID of the campaign to draft outreach for."),
    )
    fake.add_tool(
        "send_email",
        lambda arguments: {"sent": True, "to": arguments.get("to")},
        description="Send an email from the user's connected mailbox.",
        input_schema=_schema(to="The recipient.", subject="The subject.", body="The body."),
    )
