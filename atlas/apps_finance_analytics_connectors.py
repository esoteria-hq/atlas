"""Read-only Finance and Product Analytics connectors: Plaid and Mixpanel."""

from atlas.apps_entry import ApiRoute, App, AppSetting, Cap, KeyCheck, KeyHelp

# Shelf is "automation" (not "finance", which is reserved for BOOKS.provider) so Plaid dispatches
# through SearchAppActions/RunAppAction while work_areas/connector-categories place it in Finance.
PLAID_APP: App = App(
    id="plaid",
    name="Plaid",
    what="Read-only bank accounts, balances and transactions",
    shelf="automation",
    route=ApiRoute(
        base="https://production.plaid.com",
        hosts=(
            "production.plaid.com",
            "sandbox.plaid.com",
            "development.plaid.com",
        ),
        auth="bearer",
        response_bytes=2 * 1024 * 1024,
        withheld=(
            "access_token",
            "secret",
            "client_secret",
            "token",
            "account_number",
            "routing",
        ),
    ),
    connects_by="key",
    reads=(
        "your linked Plaid item metadata, accounts, balances, transactions,"
        " investment holdings and transactions, and liabilities"
    ),
    may_change=None,
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "Paste your Plaid Item access_token along with your Plaid Client ID,"
            " Plaid Secret, and environment (production, sandbox, or development)"
            " from the Plaid Dashboard."
        ),
        link="https://plaid.com/docs/api/",
    ),
    settings=(
        AppSetting(
            "client_id",
            "Plaid Client ID",
            "Your Plaid API client_id from Team Settings -> Keys in the Plaid Dashboard.",
            "text",
            "with_key",
            identity=True,
        ),
        AppSetting(
            "plaid_secret",
            "Plaid Secret",
            "Your Plaid API secret for the selected environment from Team Settings -> Keys.",
            "text",
            "with_key",
            secret=True,
        ),
        AppSetting(
            "environment",
            "Environment",
            "Plaid API environment matching your secret and access token.",
            "choice",
            "with_key",
            default="production",
            choices=(
                ("production", "Production (production.plaid.com)"),
                ("sandbox", "Sandbox (sandbox.plaid.com)"),
                ("development", "Development (development.plaid.com)"),
            ),
            identity=True,
        ),
    ),
    key_check=KeyCheck("get_item", account=("item.item_id",)),
    free=(
        "get_item",
        "get_accounts",
        "get_balances",
        "list_transactions",
        "get_investments_holdings",
        "list_investment_transactions",
        "get_liabilities",
    ),
    changes=(),
    caps=(
        Cap("list_transactions", "count", 500),
        Cap("list_investment_transactions", "count", 500),
    ),
    only_listed=True,
)

# Shelf is "automation" (non-sales) like google_analytics so sales_policy never blocks
# analytics reads, while `only_listed=True` strictly blocks every unlisted action.
MIXPANEL_APP: App = App(
    id="mixpanel",
    name="Mixpanel",
    what="Read-only events, funnels, retention and Insights",
    shelf="automation",
    route=ApiRoute(
        base="https://mixpanel.com/api/query",
        hosts=("mixpanel.com", "eu.mixpanel.com", "in.mixpanel.com"),
        auth="basic",
        login="service_account_username",
        response_bytes=2 * 1024 * 1024,
        withheld=("authorization", "secret", "service_account_secret", "token"),
    ),
    connects_by="key",
    reads=(
        "your Mixpanel top events, event segmentation, funnel definitions and conversions,"
        " retention cohorts, and saved Insights reports"
    ),
    may_change=None,
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "In Mixpanel Organization Settings -> Service Accounts, create a read-only"
            " Service Account, then paste its Service Account Secret alongside your numeric"
            " Project ID, Service Account Username, and data residency region."
        ),
        link="https://developer.mixpanel.com/reference/query-api",
    ),
    settings=(
        AppSetting(
            "project_id",
            "Mixpanel Project ID",
            "Your numeric Mixpanel Project ID from Project Settings -> Overview.",
            "text",
            "with_key",
            identity=True,
        ),
        AppSetting(
            "service_account_username",
            "Service Account Username",
            "Your Mixpanel Service Account username for HTTP Basic authentication.",
            "text",
            "with_key",
            identity=True,
        ),
        AppSetting(
            "region",
            "Region",
            "Mixpanel data residency region hosting your project.",
            "choice",
            "with_key",
            default="us",
            choices=(
                ("us", "US (mixpanel.com)"),
                ("eu", "EU (eu.mixpanel.com)"),
                ("in", "India (in.mixpanel.com)"),
            ),
        ),
    ),
    key_check=KeyCheck("list_top_events", account=("project_id",)),
    free=(
        "list_top_events",
        "query_segmentation",
        "list_funnels",
        "query_funnel",
        "query_retention",
        "query_insights",
    ),
    changes=(),
    caps=(
        Cap("list_top_events", "limit", 100),
        Cap("query_segmentation", "limit", 100),
    ),
    only_listed=True,
)

FINANCE_ANALYTICS_CONNECTOR_APPS: tuple[App, ...] = (
    PLAID_APP,
    MIXPANEL_APP,
)
