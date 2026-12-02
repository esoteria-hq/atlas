"""API connections for website research and sending-domain work."""

from atlas.apps_entry import ApiRoute, App, AppSetting, BalanceRead, CreditAction, KeyCheck, KeyHelp

WEB_API_APPS: tuple[App, ...] = (
    App(
        id="firecrawl",
        name="Firecrawl",
        what="Searches and reads websites",
        shelf="research",
        route=ApiRoute("https://api.firecrawl.dev/v2", hosts=("api.firecrawl.dev",)),
        connects_by="key",
        reads="web pages, site maps, search results, research job results and remaining credits",
        may_change="Website research jobs you request, using your Firecrawl credits",
        who_signed_in=None,
        key_help=KeyHelp(
            words="Copy an API key from your Firecrawl dashboard. Atlas keeps one Firecrawl"
            " connection; reconnecting replaces its key.",
            link="https://www.firecrawl.dev/app/api-keys",
        ),
        key_check=KeyCheck("get_credit_usage"),
        free=(
            "get_credit_usage",
            "get_crawl",
            "get_crawl_errors",
            "get_batch_scrape",
            "get_batch_errors",
            "get_extract",
            "get_agent",
            "get_scrape",
        ),
        credits=tuple(
            CreditAction(
                action,
                None,
                person_lookup=False,
                in_words="Uses Firecrawl credits; cost depends on pages, formats and options",
            )
            for action in (
                "scrape",
                "search",
                "map",
                "start_crawl",
                "start_batch_scrape",
                "start_extract",
                "start_agent",
            )
        ),
        balance=BalanceRead("get_credit_usage", "remainingCredits"),
        only_listed=True,
    ),
    App(
        id="mailgun",
        name="Mailgun",
        what="Email delivery for your sending domain",
        shelf="outreach",
        route=ApiRoute(
            "https://api.mailgun.net",
            hosts=("api.mailgun.net", "api.eu.mailgun.net"),
            auth="basic",
            basic_user="api",
            region_bases={"us": "https://api.mailgun.net", "eu": "https://api.eu.mailgun.net"},
            bound_parameters={"name": "domain", "domain_name": "domain", "domain": "domain"},
            withheld=("smtp_password", "password", "api_key", "secret"),
        ),
        connects_by="key",
        who_signed_in=None,
        reads="your selected domain, DNS status, delivery events, statistics, templates"
        " and suppressions",
        may_change="Email messages and templates you request for this domain",
        key_help=KeyHelp(
            words="Use a Mailgun API key with permission to read this domain. Domain sending keys"
            " cannot read delivery diagnostics. Choose the region where the domain is hosted.",
            link="https://app.mailgun.com/settings/api_security",
        ),
        settings=(
            AppSetting(
                "region",
                "Region",
                "Where this domain is hosted in Mailgun.",
                "choice",
                "with_key",
                "us",
                (("us", "US"), ("eu", "EU")),
                identity=True,
            ),
            AppSetting(
                "domain",
                "Sending domain",
                "For example, mg.yourcompany.com.",
                "text",
                "with_key",
                identity=True,
            ),
        ),
        key_check=KeyCheck(
            "get_domain", account=("domain.name",), matches_settings={"domain.name": "domain"}
        ),
        free=(
            "get_domain",
            "get_events",
            "get_stats",
            "list_templates",
            "get_template",
            "list_template_versions",
            "get_template_version",
            "list_bounces",
            "get_bounce",
            "list_complaints",
            "get_complaint",
            "list_unsubscribes",
            "get_unsubscribe",
        ),
        changes=("send_message", "create_template", "create_template_version"),
        seen_by_others=("send_message",),
        only_listed=True,
    ),
)
