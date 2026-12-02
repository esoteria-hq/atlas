"""Scripted fake of Mercury's MCP server and its sign-in (`fake_finance_mcp`'s machinery).

Mercury answers as its server's live metadata did (read 2026-10-12, `.scratch/finance-connections/
catalogue.md`): the MCP server at `https://mcp.mercury.com/mcp`, whose protected-resource metadata
is only at the host's root; its issuer `https://mcp.mercury.com/`, written with a trailing slash;
authorize, token and registration endpoints on the same host, and no revocation endpoint. Each
user is in one Mercury organization (`org_id`, `org_name`), which `getOrganization` answers in the
shape Mercury's REST `GET /organization` does.
"""

from typing import Any

from atlas.integrations.mercury import mercury_app
from atlas.integrations.oauth import OAuthApp
from tests.fakes.fake_finance_mcp import FakeFinanceMcp, FinanceUser

type Json = dict[str, Any]

HOST = "https://mcp.mercury.com"
MCP_URL = f"{HOST}/mcp"
REGISTER_URL = f"{HOST}/register"
AUTHORIZE_URL = f"{HOST}/authorize"


class FakeMercury(FakeFinanceMcp):
    """Mercury's sign-in server and MCP server."""

    NAME = "Mercury"
    PREFIX = "mercury"
    RESOURCE = MCP_URL
    RESOURCE_METADATA = f"{HOST}/.well-known/oauth-protected-resource"
    ISSUER = HOST
    SLASHED = True
    SERVER_METADATA = f"{HOST}/.well-known/oauth-authorization-server"
    AUTHORIZE_URL = AUTHORIZE_URL
    TOKEN_URL = f"{HOST}/token"
    REGISTER_URL = REGISTER_URL
    SCOPES = (
        "read",
        "offline_access",
        "transactions:request",
        "transfers:request",
        "categories:create",
        "categories:edit",
        "transactions:update",
    )
    # Mercury's reads Atlas may call (docs.mercury.com/docs/supported-tools-on-mercury-mcp.md).
    ALLOWED = (
        "getOrganization",
        "getAccounts",
        "getAccount",
        "listTransactions",
        "getTransactionById",
        "getAccountStatements",
        "listCards",
        "listCategories",
        "listCredit",
        "getTreasury",
        "getRecipients",
        "listInvoices",
        "getInvoice",
        "listCustomers",
        "getUsers",
    )
    # Mercury's tools that move money or change it, which Atlas must never call.
    NEVER_CALLED = (
        "requestSendMoney",
        "requestTransferMoney",
        "createCategory",
        "editCategory",
        "updateTransaction",
    )

    def app(self) -> OAuthApp:
        return mercury_app()

    def _who(self, tool: str, user: FinanceUser) -> Json | None:
        if tool != "getOrganization":
            return None
        return {"organization": {"id": user.org_id, "legalBusinessName": user.org_name}}
