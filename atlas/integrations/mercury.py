"""Mercury, through its own MCP server, signing in as the rep (`finance_mcp`), reads only: Atlas's
catalogue of Mercury's tools, the allow-list (`.scratch/finance-connections/catalogue.md`,
Mercury), and whose account a sign-in is (`getOrganization`). Atlas asks Mercury for `read` and
`offline_access` alone, never a scope that requests money or changes anything, and its catalogue
holds no change: Mercury is read-only, and nothing that moves money is ever in it.

Mercury has no "who am I" tool, so a Mercury connection is its organization: keyed by the
organization's id, named by its legal name, with no address. Mercury names its MCP tools by its
REST operation ids and publishes no MCP argument schemas, so each argument here is Atlas's own,
sent as the REST endpoint names it (`account_id` as `accountId`); amounts are whole dollars
(`25000.5`) in its REST answers, shown as USD money. Ticket 14's live test checks the arguments,
the organization's shape and the amounts against a signed-in Mercury.
"""

from typing import Any

import httpx

from atlas.integrations import money
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_catalogue import Catalogue, FinanceAction
from atlas.integrations.finance_mcp import FinanceMcp
from atlas.integrations.json_shapes import json_object
from atlas.integrations.mcp_sign_in import McpServer
from atlas.integrations.oauth import Account, OAuthApp, OAuthError

type Json = dict[str, Any]

MCP_URL = "https://mcp.mercury.com/mcp"
_READ = ("read",)
# The fields Mercury writes an amount of money in, as whole dollars.
_AMOUNTS = frozenset({"amount", "availableBalance", "currentBalance"})
# Atlas's argument names, as Mercury's REST endpoints name them.
_SERVER_NAMES = {
    "account_id": "accountId",
    "transaction_id": "transactionId",
    "invoice_id": "invoiceId",
}

_DATE = {"type": "string", "description": "A day, YYYY-MM-DD."}
_ACCOUNT_ID = {"type": "string", "description": "The Mercury account's id, from accounts_list."}


def _object(properties: Json, *required: str) -> Json:
    return {"type": "object", "properties": properties, "required": list(required)}


def _server_arguments(arguments: Json) -> Json:
    return {_SERVER_NAMES.get(name, name): value for name, value in arguments.items()}


def _read(name: str, call: str, description: str, arguments: Json | None = None) -> FinanceAction:
    return FinanceAction(
        name=name,
        kind="read",
        description=description,
        call=call,
        arguments=arguments or _object({}),
        server_arguments=_server_arguments,
        scopes=_READ,
    )


CATALOGUE = Catalogue(
    provider="mercury",
    actions=(
        _read("organization", "getOrganization", "The company's Mercury organization."),
        _read("accounts_list", "getAccounts", "The company's Mercury accounts and balances."),
        _read(
            "account_get",
            "getAccount",
            "One Mercury account and its balances.",
            _object({"account_id": _ACCOUNT_ID}, "account_id"),
        ),
        _read(
            "transactions_list",
            "listTransactions",
            "A Mercury account's transactions, newest first: who paid or was paid, the amount,"
            " the kind (such as an incoming wire) and its status. Answers whether a payment"
            " landed.",
            _object(
                {
                    "account_id": _ACCOUNT_ID,
                    "start": _DATE,
                    "end": _DATE,
                    "search": {"type": "string", "description": "Words in the counterparty."},
                    "status": {
                        "type": "string",
                        "enum": ["pending", "sent", "cancelled", "failed"],
                    },
                }
            ),
        ),
        _read(
            "transaction_get",
            "getTransactionById",
            "One Mercury transaction.",
            _object({"transaction_id": {"type": "string"}}, "transaction_id"),
        ),
        _read(
            "statements_list",
            "getAccountStatements",
            "A Mercury account's monthly statements.",
            _object({"account_id": _ACCOUNT_ID, "start": _DATE, "end": _DATE}, "account_id"),
        ),
        _read("cards_list", "listCards", "The company's Mercury cards."),
        _read("categories_list", "listCategories", "The categories Mercury files spending under."),
        _read("credit", "listCredit", "The company's Mercury credit accounts."),
        _read("treasury", "getTreasury", "The company's Mercury Treasury."),
        _read("recipients_list", "getRecipients", "Who the company pays from Mercury."),
        _read("invoices_list", "listInvoices", "The invoices the company sent from Mercury."),
        _read(
            "invoice_get",
            "getInvoice",
            "One invoice sent from Mercury, and whether it is paid.",
            _object({"invoice_id": {"type": "string"}}, "invoice_id"),
        ),
        _read("customers_list", "listCustomers", "The customers the company invoices in Mercury."),
        _read("users_list", "getUsers", "The people in the company's Mercury."),
    ),
)


async def _who(mercury: FinanceMcp, http: httpx.AsyncClient, access_token: str) -> Account:
    """Whose Mercury it is: the organization, keyed by its id. Raises OAuthError."""
    try:
        answer = await mercury.call(http, access_token, "organization", {})
    except (ProviderError, httpx.HTTPError) as error:
        raise OAuthError("profile_failed", str(error)) from error
    organization = json_object(answer.get("organization")) or answer
    organization_id = str(organization.get("id") or "")
    named = str(organization.get("legalBusinessName") or organization.get("name") or "")
    if not (organization_id and named):
        raise OAuthError("no_account", "Mercury didn't say whose account it is.")
    return Account("", named, member=organization_id)


MERCURY = FinanceMcp(
    server=McpServer(
        provider="mercury",
        name="Mercury",
        resource=MCP_URL,
        issuer="https://mcp.mercury.com",
        scopes=("offline_access", *CATALOGUE.scopes),
    ),
    catalogue=CATALOGUE,
    who=_who,
    money=lambda answer: money.in_major_units(answer, _AMOUNTS, "USD"),
)


def mercury_app() -> OAuthApp:
    """Mercury's sign-in as the providers list holds it."""
    return MERCURY.app()
