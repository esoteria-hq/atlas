"""The research apps of the apps table (`atlas.apps`), on the Connectors page's Research shelf, in
the order it lists them."""

from atlas.apps_entry import (
    ApiRoute,
    App,
    BalanceInAnswers,
    BalanceRead,
    Cap,
    CreditAction,
    KeyCheck,
    KeyHelp,
    McpRoute,
    RegistersItself,
    WhoSignedIn,
)

_THEIRSTACK_WEBHOOK = (
    "each job it sends costs 1 credit and each company 3, on every scan while it is on: with no"
    " listening_start_time it sends every past match first, with no max_events_per_day it has no"
    " daily cap, and turned back on it sends all it missed while off"
)

_CORESIGNAL_RECORDS: dict[float, tuple[str, ...]] = {
    20: (
        *("read_base_company", "find_base_company", "read_clean_company", "find_clean_company"),
        *("enrich_clean_company", "read_multi_source_company", "find_multi_source_company"),
        *("enrich_multi_source_company", "read_base_employee", "find_base_employee"),
        *("read_clean_employee", "find_clean_employee", "enrich_clean_employee"),
        *("read_multi_source_employee", "find_multi_source_employee"),
        "enrich_multi_source_employee",
    ),
    10: ("read_company_headcounts", "find_company_headcounts"),
    1: ("read_base_job", "read_multi_source_job", "read_post_company", "read_post_employee"),
}
_CORESIGNAL_PREVIEWS = (
    *("preview_base_companies", "preview_base_company_query", "preview_base_employees"),
    *("preview_base_employee_query", "preview_base_jobs", "preview_base_job_query"),
    *("preview_clean_company_query", "preview_clean_employee_query"),
    *("preview_multi_source_companies_by_filter", "preview_multi_source_company_query"),
    *("preview_multi_source_employee_query", "preview_multi_source_job_query"),
)
# Coresignal's answers carry an x-credits-remaining header.
_CORESIGNAL_ONE_JOB: dict[str, object] = {"query": {"match_all": {}}, "items_per_page": 1}

_EXPLORIUM_INTENT = {"filters.business_intent_topics": 2.0}

RESEARCH_APPS: tuple[App, ...] = (
    App(
        id="theirstack",
        name="TheirStack",
        what="Finds companies by their tech and hiring",
        shelf="research",
        route=McpRoute("https://api.theirstack.com/mcp", scopes=("openid", "email", "profile")),
        connects_by="sign_in",
        reads="companies by the technologies they use and the jobs they post, job postings, your"
        " company lists, saved searches and webhooks, and your credits",
        may_change="Changes to your company lists and saved searches you ask for, and searches"
        " and webhooks, which spend your credits only on your yes",
        # None of its tools says who signed in: TheirStack keeps one connection.
        who_signed_in=None,
        free=(
            "get_catalog_keywords",
            "get_catalog_industries",
            "get_catalog_locations",
            "get_catalog_jobs_companies_per_job_country_code",
            "get_catalog_companies_per_company_country_code",
            "get_keyword_categories",
            "get_keyword_subcategories",
            "get_company_lists",
            "get_company_lists_by_id",
            "get_companies_in_list",
            "get_saved_searches",
            "get_saved_searches_by_id",
            "get_webhooks",
            "get_webhooks_by_id",
            "get_webhooks_event_types",
            "get_webhooks_volume_estimate",
            "get_webhooks_events",
            "get_webhooks_events_count",
            "get_webhooks_events_count_aggregated",
            "get_billing_credit_balance",
            "get_credit_consumption_facets",
            "get_requests",
            "get_request_analytics",
            "get_requests_count",
            "get_email_preferences",
            "generate_app_url",
            "get_support_tickets",
            "get_support_ticket",
            "get_support_ticket_conversation",
        ),
        changes=(
            "create_company_list",
            "rename_company_list",
            "add_companies_to_list",
            "add_companies_to_multiple_lists",
            "duplicate_company_list",
            "create_saved_search",
            "update_saved_search",
            "update_email_preferences",
        ),
        never=(
            "cancel_subscription",
            "cancel_billing_invoice",
            "add_member_to_team",
            "get_teams_credits_consumption",
            "get_api_keys_usage",
            "get_member_api_keys_usage",
            "get_request_facets",
            "delete_company_list",
            "remove_companies_from_list",
            "get_datasets",
            # Requests, reports and feedback reach TheirStack's people.
            "request_technology",
            "report_data_bug",
            "share_feedback",
        ),
        credits=(
            CreditAction("search_jobs", 1, items="limit", only_on_result=True, person_lookup=False),
            CreditAction(
                "search_companies", 3, items="limit", only_on_result=True, person_lookup=False
            ),
            CreditAction("get_company_technographics", 3, only_on_result=True, person_lookup=False),
            CreditAction("get_company_buying_intents", 3, only_on_result=True, person_lookup=False),
            CreditAction("create_webhook", None, in_words=_THEIRSTACK_WEBHOOK),
            CreditAction("update_webhook", None, in_words=_THEIRSTACK_WEBHOOK),
            CreditAction("update_webhook_status", None, in_words=_THEIRSTACK_WEBHOOK),
        ),
        balance=BalanceRead("get_billing_credit_balance", credits_left="api_credits"),
        # 25 is TheirStack's default; more results cost more credits.
        caps=(Cap("search_jobs", "limit", 25), Cap("search_companies", "limit", 25)),
    ),
    App(
        id="storeleads",
        name="Store Leads",
        what="Finds online stores",
        shelf="research",
        route=McpRoute("https://storeleads.app/mcp", scopes=("domains.read",)),
        connects_by="sign_in",
        reads="online stores and their apps, technologies and products (needs a Store Leads Pro"
        " plan or above)",
        may_change=None,
        # None of its tools says who signed in: Store Leads keeps one connection.
        who_signed_in=None,
        # Store Leads' tools cost nothing a call: the plan pays for them.
        free=(
            "search_domains",
            "get_domain",
            "bulk_get_domains",
            "company_to_domain",
            "detect_domain",
            "search_apps",
            "get_app",
            "get_app_reviews",
            "search_technologies",
            "get_technology",
            "get_products_for_domain",
        ),
    ),
    App(
        id="explorium",
        name="Explorium",
        what="Companies and people by your filters",
        shelf="research",
        # Explorium's server serves no resource metadata: its sign-in server is its own host.
        route=McpRoute("https://mcp-v2.explorium.ai/mcp"),
        connects_by="sign_in",
        reads="companies and people by your filters, their events, firmographics and contact"
        " details, and counts of them",
        may_change="Lookups and enrichments, which spend your credits only on your yes",
        # None of its tools says who signed in: Explorium keeps one connection.
        who_signed_in=None,
        switched_off=(
            "Explorium's Terms: its data is for internal business purposes, with no systematic or"
            " automated data collection (old Atlas's terms review, 2026-09-29)."
        ),
        # Explorium doesn't publish its credit rates for matching, events and enrichments.
        free=("fetch-businesses-statistics", "fetch-prospects-statistics"),
        credits=(
            CreditAction(
                "fetch-businesses",
                1,
                items="page_size",
                only_on_result=True,
                costlier_when=_EXPLORIUM_INTENT,
            ),
            CreditAction(
                "fetch-prospects",
                1,
                items="page_size",
                only_on_result=True,
                costlier_when=_EXPLORIUM_INTENT,
            ),
            CreditAction("enrich-prospects", 5, items="prospect_ids", only_on_result=True),
        ),
        caps=(
            *(Cap(fetch, "page_size", 100) for fetch in ("fetch-businesses", "fetch-prospects")),
            *(Cap(fetch, "size", 100) for fetch in ("fetch-businesses", "fetch-prospects")),
        ),
    ),
    App(
        id="coresignal",
        name="Coresignal",
        what="Company and people records",
        shelf="research",
        # Coresignal's MCP server charges 20 credits for a search the API runs free; a search
        # answers ids only, the next page's cursor and its count of matches in its headers.
        route=ApiRoute(
            "https://api.coresignal.com/cdapi/v2",
            hosts=("api.coresignal.com",),
            auth="apikey",
            answer_headers={
                "x-credits-remaining": "credits_remaining",
                "x-next-page-after": "next_page_after",
                "x-total-results": "total_results",
                "x-snapshot-token": "snapshot_token",
            },
        ),
        connects_by="key",
        reads="companies, people and job postings, their posts and headcount over time, and your"
        " credits",
        may_change="Lookups of companies, people, jobs and posts, which spend your credits only"
        " on your yes",
        who_signed_in=None,
        key_help=KeyHelp(
            words="In Coresignal's dashboard, copy your key from API keys on its home page, and"
            " paste it here.",
            link="https://dashboard.coresignal.com",
        ),
        key_check=KeyCheck("search_base_job_query", arguments=_CORESIGNAL_ONE_JOB),
        free=(
            *("search_base_companies", "search_base_company_query", "search_base_employees"),
            *("search_base_employee_query", "search_base_jobs", "search_base_job_query"),
            *("search_clean_company_query", "search_clean_employee_query"),
            *("search_multi_source_companies_by_filter", "search_multi_source_company_query"),
            *("search_multi_source_employee_query", "search_multi_source_job_query"),
            *("semantic_search_multi_source_company_query", "search_post_company"),
            *("semantic_search_multi_source_employee_query", "search_post_employee"),
            *("semantic_search_multi_source_job_query", "filter_post_companies"),
            "filter_post_employees",
        ),
        credits=(
            *(
                CreditAction(action, cost, only_on_result=True, person_lookup="employee" in action)
                for cost, actions in _CORESIGNAL_RECORDS.items()
                for action in actions
            ),
            *(CreditAction(action, 20, person_lookup=False) for action in _CORESIGNAL_PREVIEWS),
            CreditAction("agentic_search_fast", 20, person_lookup=False),
            CreditAction("agentic_search_reasoning", 100, person_lookup=False),
        ),
        # No free read says its balance, so its answers' header says it.
        balance=BalanceInAnswers("credits_remaining"),
    ),
    App(
        id="monid",
        name="Monid",
        what="Free social, web and data tools",
        shelf="research",
        route=ApiRoute(
            "https://api.monid.ai/v1",
            hosts=("api.monid.ai",),
            sign_in=RegistersItself(
                "https://clerk.app.monid.ai",
                scopes=("openid", "profile", "email", "offline_access", "user:org:read"),
                resource_by_default=True,
            ),
            idempotent_actions=("run_paid",),
            response_bytes=2_000_000,
        ),
        connects_by="sign_in",
        reads="public Reddit, YouTube, TikTok, Instagram, LinkedIn search and web data for free,"
        " catalog metadata, run status and your Monid wallet balance",
        may_change="Pay-per-call read-only data runs from your Monid wallet, only on your yes",
        who_signed_in=WhoSignedIn(
            "get_me",
            account=("workspace.workspaceId", "user.userId"),
            address="user.email",
            name=("user.username",),
        ),
        free=(
            "get_me",
            "list_workspaces",
            "get_balance",
            "discover",
            "inspect",
            "run_free",
            "get_run",
            "stop_run",
        ),
        credits=(
            CreditAction(
                "run_paid",
                None,
                person_lookup=False,
                in_words="Charges your Monid wallet up to maxCost USD (metered endpoints may vary)",
            ),
        ),
        balance=BalanceRead("get_balance", credits_left="balance.value"),
        only_listed=True,
    ),
    App(
        id="treg",
        name="Treg",
        what="4,300+ live data, SEO, social and AI generation tools",
        shelf="research",
        route=McpRoute(
            "https://treg.to/mcp/",
            scopes=("treg:catalog", "treg:call", "treg:read"),
        ),
        connects_by="sign_in",
        reads="live tool catalog, pricing, reliability stats, your Treg team balance,"
        " your team's registered tools, and saved call results",
        may_change="Pay-per-call read-only data, enrichment, SEO, social and generation"
        " calls from your Treg balance, only on your yes",
        who_signed_in=WhoSignedIn(
            "balance",
            account=("team", "identity"),
            address="identity",
            name=("team_name",),
        ),
        free=(
            "catalog_search",
            "catalog_get",
            "balance",
            "my_tools",
            "resources_list",
            "call_result",
        ),
        credits=(
            CreditAction(
                "call",
                None,
                person_lookup=False,
                in_words=(
                    "Charges your Treg balance up to max_cost_usd USD"
                    " (0% markup; misses on per-success tools and your own keys cost $0)"
                ),
            ),
            CreditAction(
                "call_media",
                None,
                person_lookup=False,
                in_words=(
                    "Charges your Treg balance up to max_cost_usd USD"
                    " (0% markup; misses on per-success tools and your own keys cost $0)"
                ),
            ),
        ),
        balance=BalanceRead("balance", credits_left="balance_usd"),
        only_listed=True,
    ),
)
