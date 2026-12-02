"""Each finance app's integration, by provider id: the MCP server (`FinanceMcp`) or REST API
(`FinanceApi`) Atlas reaches it through, with its catalogue. Its clients
(`connections.finance.clients`), an MCP one's sign-in (`integrations.providers`) and Custom MCP's
refusal of a switched-off finance server all read it, so a finance app's integration is named
once."""

from types import MappingProxyType

from atlas.integrations import brex, expensify, link, mercury, navan, quickbooks, ramp, stripe, xero
from atlas.integrations import zoho_books as books
from atlas.integrations.finance_api import FinanceApi
from atlas.integrations.finance_mcp import FinanceMcp

# In the order their clients are listed (`connections.reach._CLIENTS`, which orders the products
# named for a kind of work).
FINANCE_APPS: MappingProxyType[str, FinanceMcp | FinanceApi] = MappingProxyType(
    {
        "brex": brex.BREX,
        "mercury": mercury.MERCURY,
        "expensify": expensify.EXPENSIFY,
        "navan": navan.NAVAN,
        "ramp": ramp.RAMP,
        "stripe": stripe.STRIPE,
        "link": link.LINK,
        "quickbooks": quickbooks.QUICKBOOKS,
        "xero": xero.XERO,
        "zoho_books": books.BOOKS,
    }
)


def finance_mcp(provider: str) -> FinanceMcp:
    """The MCP server of the finance app `provider`. Raises KeyError for any other."""
    finance = FINANCE_APPS[provider]
    if not isinstance(finance, FinanceMcp):
        raise KeyError(f"{provider} isn't reached through its MCP server")
    return finance
