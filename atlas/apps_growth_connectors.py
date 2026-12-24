"""Growth and commerce connectors: Shopify, GA4, Search Console, Google Ads, and Meta Ads."""

from atlas.apps_entry import ApiRoute, App, AppSetting, Cap, KeyCheck, KeyHelp

SHOPIFY_APP: App = App(
    id="shopify",
    name="Shopify",
    what="Store orders, products, customers and inventory",
    shelf="outreach",
    route=ApiRoute(
        base="https://myshopify.com/admin/api/2025-01",
        hosts=("myshopify.com",),
        auth="x_api_key",
        response_bytes=2 * 1024 * 1024,
        withheld=(
            "access_token",
            "token",
            "X-Shopify-Access-Token",
            "api_key",
            "password",
        ),
    ),
    connects_by="key",
    reads=(
        "your Shopify shop profile, orders, products, customers, inventory levels,"
        " locations, and collections"
    ),
    may_change=(
        "Draft orders, product updates, and order cancellations, only on your explicit approval"
    ),
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "In Shopify Admin, open Settings, then Apps and sales channels, then Develop apps."
            " Create a custom app with the Admin API scopes you need, install it, and paste the"
            " Admin API access token alongside your <store>.myshopify.com domain."
        ),
        link="https://shopify.dev/docs/apps/build/authentication-authorization/access-tokens/generate-app-access-tokens-admin",
    ),
    settings=(
        AppSetting(
            "shop_domain",
            "Shopify store domain",
            "Your store's myshopify.com domain, for example acme-store.myshopify.com.",
            "text",
            "with_key",
            identity=True,
        ),
    ),
    key_check=KeyCheck("get_shop", account=("shop.id",)),
    free=(
        "get_shop",
        "list_orders",
        "get_order",
        "list_products",
        "get_product",
        "list_customers",
        "get_customer",
        "list_inventory_levels",
        "list_locations",
        "list_collections",
    ),
    changes=(
        "create_draft_order",
        "update_product",
        "cancel_order",
    ),
    seen_by_others=(
        "create_draft_order",
        "update_product",
        "cancel_order",
    ),
    caps=(
        Cap("list_orders", "limit", 250),
        Cap("list_products", "limit", 250),
        Cap("list_customers", "limit", 250),
        Cap("list_inventory_levels", "limit", 250),
        Cap("list_collections", "limit", 250),
    ),
    only_listed=True,
)

# Shelf is "automation" (non-sales) so `list_key_events` is not blocked by sales_policy's
# credential-word filter on "key" and `only_listed=True` strictly blocks every unlisted action.
GOOGLE_ANALYTICS_APP: App = App(
    id="google_analytics",
    name="Google Analytics",
    what="Read-only GA4 traffic reports, live users and events",
    shelf="automation",
    route=ApiRoute(
        base="https://analyticsdata.googleapis.com",
        hosts=("analyticsdata.googleapis.com", "analyticsadmin.googleapis.com"),
        auth="bearer",
        response_bytes=2 * 1024 * 1024,
        withheld=(
            "access_token",
            "refresh_token",
            "private_key",
            "private_key_id",
            "client_secret",
            "token",
        ),
    ),
    connects_by="key",
    reads=(
        "your Google Analytics 4 account summaries, property settings, traffic and conversion"
        " reports, realtime metrics, metadata, and key events"
    ),
    may_change=None,
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "Paste a Google OAuth Bearer access token with analytics.readonly scope or a Google"
            " Cloud Service Account JSON key granted Viewer access to your GA4 property, along"
            " with your numeric GA4 Property ID."
        ),
        link="https://developers.google.com/analytics/devguides/reporting/data/v1",
    ),
    settings=(
        AppSetting(
            "property_id",
            "GA4 Property ID",
            "Numeric GA4 Property ID, for example 123456789 or properties/123456789.",
            "text",
            "with_key",
            identity=True,
        ),
    ),
    key_check=KeyCheck("get_property", account=("name",)),
    free=(
        "list_account_summaries",
        "get_property",
        "run_report",
        "run_realtime_report",
        "get_metadata",
        "list_key_events",
    ),
    changes=(),
    caps=(
        Cap("list_account_summaries", "pageSize", 200),
        Cap("list_key_events", "pageSize", 200),
        Cap("run_report", "limit", 10000),
        Cap("run_realtime_report", "limit", 10000),
    ),
    only_listed=True,
)

# Shelf is "automation" (non-sales) like google_analytics; `only_listed=True` blocks unlisted calls.
GOOGLE_SEARCH_CONSOLE_APP: App = App(
    id="google_search_console",
    name="Google Search Console",
    what="Read-only search traffic, queries, sitemaps and URL indexing",
    shelf="automation",
    route=ApiRoute(
        base="https://searchconsole.googleapis.com",
        hosts=("searchconsole.googleapis.com",),
        auth="bearer",
        response_bytes=2 * 1024 * 1024,
        withheld=(
            "access_token",
            "refresh_token",
            "private_key",
            "private_key_id",
            "client_secret",
            "token",
        ),
    ),
    connects_by="key",
    reads=(
        "your Google Search Console verified sites, search analytics performance reports,"
        " sitemaps, and URL index inspection results"
    ),
    may_change=None,
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "Paste a Google OAuth Bearer access token with webmasters.readonly scope or a Google"
            " Cloud Service Account JSON key granted access to your Search Console properties."
            " Optionally add a default site URL."
        ),
        link="https://developers.google.com/webmaster-tools/v1/api_reference_index",
    ),
    settings=(
        AppSetting(
            "site_url",
            "Default Site URL (optional)",
            "Optional default Search Console property, for example https://example.com/ or"
            " sc-domain:example.com.",
            "text",
            "with_key",
            default="",
        ),
    ),
    key_check=KeyCheck("list_sites", account=()),
    free=(
        "list_sites",
        "get_site",
        "query_search_analytics",
        "list_sitemaps",
        "get_sitemap",
        "inspect_url",
    ),
    changes=(),
    caps=(Cap("query_search_analytics", "rowLimit", 25000),),
    only_listed=True,
)

GOOGLE_ADS_APP: App = App(
    id="google_ads",
    name="Google Ads",
    what="Google Ads campaigns, keywords, metrics and budgets",
    shelf="outreach",
    route=ApiRoute(
        base="https://googleads.googleapis.com",
        hosts=("googleads.googleapis.com",),
        auth="bearer",
        bound_secret_headers={"developer-token": "developer_token"},
        response_bytes=2 * 1024 * 1024,
        withheld=("access_token", "refresh_token", "developer_token", "token"),
    ),
    connects_by="key",
    reads=(
        "your accessible Google Ads accounts, customer details, campaigns, performance metrics,"
        " ad groups, keywords, and read-only GAQL queries"
    ),
    may_change=(
        "Campaign pause/enable changes and campaign budget updates, only on your explicit approval"
    ),
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "Paste an OAuth Bearer access token with the adwords scope, your Google Ads Developer"
            " Token (Tools & Settings -> API Center), your 10-digit Customer ID, and an optional"
            " Manager Account (login-customer-id)."
        ),
        link="https://developers.google.com/google-ads/api/docs/first-call/overview",
    ),
    settings=(
        AppSetting(
            "customer_id",
            "Customer ID",
            "Your 10-digit Google Ads Customer ID, for example 123-456-7890 or 1234567890.",
            "text",
            "with_key",
            identity=True,
        ),
        AppSetting(
            "developer_token",
            "Developer Token",
            "Your Google Ads API Developer Token from Tools & Settings -> API Center.",
            "text",
            "with_key",
            secret=True,
        ),
        AppSetting(
            "login_customer_id",
            "Manager Account ID (optional)",
            "Optional 10-digit MCC login-customer-id when accessing a client account through"
            " a manager account.",
            "text",
            "with_key",
            default="",
        ),
    ),
    key_check=KeyCheck("get_customer", account=("customer.id",)),
    free=(
        "list_accessible_customers",
        "get_customer",
        "search_campaigns",
        "get_campaign_metrics",
        "search_ad_groups",
        "search_keywords",
        "search_gaql",
    ),
    changes=(
        "pause_campaign",
        "enable_campaign",
        "update_campaign_budget",
    ),
    seen_by_others=(
        "pause_campaign",
        "enable_campaign",
        "update_campaign_budget",
    ),
    caps=(
        Cap("search_campaigns", "limit", 1000),
        Cap("get_campaign_metrics", "limit", 1000),
        Cap("search_ad_groups", "limit", 1000),
        Cap("search_keywords", "limit", 1000),
        Cap("search_gaql", "page_size", 1000),
    ),
    only_listed=True,
)

META_ADS_APP: App = App(
    id="meta_ads",
    name="Meta Ads",
    what="Meta Ads campaigns, ad sets, insights and audiences",
    shelf="outreach",
    route=ApiRoute(
        base="https://graph.facebook.com/v21.0",
        hosts=("graph.facebook.com",),
        auth="bearer",
        response_bytes=2 * 1024 * 1024,
        withheld=("access_token", "token", "appsecret_proof"),
    ),
    connects_by="key",
    reads=(
        "your Meta ad account profile, campaigns, ad sets, ads, performance insights,"
        " and custom audiences"
    ),
    may_change=(
        "Campaign pause/enable changes and daily budget updates, only on your explicit approval"
    ),
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "In Meta Business Settings -> System Users, generate a Marketing API access token"
            " with ads_read (and ads_management for approved campaign updates) and paste it"
            " alongside your Ad Account ID (act_<digits>)."
        ),
        link="https://developers.facebook.com/docs/marketing-apis/overview",
    ),
    settings=(
        AppSetting(
            "ad_account_id",
            "Ad Account ID",
            "Your Meta Ad Account ID, for example act_1234567890 or 1234567890.",
            "text",
            "with_key",
            identity=True,
        ),
    ),
    key_check=KeyCheck("get_ad_account", account=("id",)),
    free=(
        "get_ad_account",
        "list_campaigns",
        "list_ad_sets",
        "list_ads",
        "get_insights",
        "list_custom_audiences",
    ),
    changes=(
        "pause_campaign",
        "enable_campaign",
        "update_campaign_budget",
    ),
    seen_by_others=(
        "pause_campaign",
        "enable_campaign",
        "update_campaign_budget",
    ),
    caps=(
        Cap("list_campaigns", "limit", 100),
        Cap("list_ad_sets", "limit", 100),
        Cap("list_ads", "limit", 100),
        Cap("get_insights", "limit", 100),
        Cap("list_custom_audiences", "limit", 100),
    ),
    only_listed=True,
)

GROWTH_CONNECTOR_APPS: tuple[App, ...] = (
    SHOPIFY_APP,
    GOOGLE_ANALYTICS_APP,
    GOOGLE_SEARCH_CONSOLE_APP,
    GOOGLE_ADS_APP,
    META_ADS_APP,
)
