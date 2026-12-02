"""Scripted fake of Brex's MCP server and its sign-in (`fake_finance_mcp`'s machinery).

Brex answers as its server's live metadata did (read 2026-10-12, `.scratch/finance-connections/
catalogue.md`): the MCP server at `https://api.brex.com/mcp`, whose protected-resource metadata
names `https://api.brex.com` first among its authorization servers; that server's metadata names
the authorize, token and revocation endpoints on `accounts-api.brex.com` and dynamic registration
at `https://api.brex.com/v3/clients`. `get_user_myself` answers who signed in, as Brex's
`GET /v2/users/me` does.
"""

from typing import Any

from atlas.integrations.brex import brex_app
from atlas.integrations.oauth import OAuthApp
from tests.fakes.fake_finance_mcp import TOKEN_LIFE as TOKEN_LIFE
from tests.fakes.fake_finance_mcp import FakeFinanceMcp, FinanceUser

type Json = dict[str, Any]

# One Brex user, in one company's Brex account.
BrexUser = FinanceUser

ISSUER = "https://api.brex.com"
MCP_URL = f"{ISSUER}/mcp"
REGISTER_URL = f"{ISSUER}/v3/clients"
ACCOUNTS = "https://accounts-api.brex.com"
AUTHORIZE_URL = f"{ACCOUNTS}/oauth2/default/v1/authorize"


class FakeBrex(FakeFinanceMcp):
    """Brex's sign-in server and MCP server."""

    NAME = "Brex"
    PREFIX = "brex"
    RESOURCE = MCP_URL
    RESOURCE_METADATA = f"{ISSUER}/.well-known/oauth-protected-resource/mcp"
    ISSUER = ISSUER
    SERVER_METADATA = f"{ISSUER}/.well-known/oauth-authorization-server"
    OTHER_SERVERS = (f"{ACCOUNTS}/oauth2/default",)
    AUTHORIZE_URL = AUTHORIZE_URL
    TOKEN_URL = f"{ACCOUNTS}/oauth2/default/v1/token"
    REGISTER_URL = REGISTER_URL
    REVOKE_URL = f"{ACCOUNTS}/oauth2/default/v1/revoke"
    SCOPES = (
        "openid",
        "offline_access",
        "email",
        "users.readonly",
        "cards.readonly",
        "cards",
        "expenses.card.readonly",
        "expenses.card",
        "expenses.bill",
        "budgets.readonly",
        "travel.trips.readonly",
        "accounts.cash.readonly",
    )
    # Brex's tools Atlas may call (developer.brex.com/docs/mcp.md).
    ALLOWED = (
        "get_user_myself",
        "list_expenses",
        "get_expense_by_id",
        "list_cards",
        "get_card_by_id",
        "list_my_limits",
        "get_expense_policy",
        "list_expense_categories",
        "get_reimbursement_payout_date",
        "list_users_by_name_or_email",
        "list_trips",
        "list_bookings",
        "list_business_accounts",
        "list_banking_transactions",
        "update_expense_memo",
        "replace_attendees_for_card_expense",
        "upload_card_expense_receipt_from_urls",
    )
    # Brex's tools Atlas must never call.
    NEVER_CALLED = (
        "assign_limit_for_card_expenses",
        "submit_feedback",
        "query_expense_analytics",
        "start_expense_download",
    )

    def app(self) -> OAuthApp:
        return brex_app()

    def _who(self, tool: str, user: FinanceUser) -> Json | None:
        if tool != "get_user_myself":
            return None
        return {
            "id": user.user_id,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "email": user.email,
            "status": "ACTIVE",
        }
