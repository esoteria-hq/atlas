"""Bounded research APIs with verified account identity and per-attempt unit admission."""

from atlas.apps_entry import ApiRoute, App, AppSetting, Cap, KeyCheck, KeyHelp

RESEARCH_API_APPS: tuple[App, ...] = (
    App(
        id="exa",
        name="Exa",
        what="Web search and page content",
        shelf="research",
        route=ApiRoute(
            "https://api.exa.ai",
            hosts=("api.exa.ai",),
            research_bounds={"search": 10, "get_contents": 5},
            response_bytes=2_000_000,
        ),
        connects_by="key",
        who_signed_in=None,
        reads="your research team, public search results and selected page content",
        may_change="Uses Exa credits for the research you request",
        key_help=KeyHelp(
            "Copy a team API key from Exa. Paid reads also need the deployment's dated "
            "research rates and unit allocation.",
            "https://dashboard.exa.ai/api-keys",
        ),
        key_check=KeyCheck("get_team", account=("id",)),
        free=("get_team",),
        caps=(Cap("search", "numResults", 10),),
        only_listed=True,
    ),
    App(
        id="apify",
        name="Apify",
        what="Actor discovery and run results",
        shelf="research",
        route=ApiRoute(
            "https://api.apify.com/v2",
            hosts=("api.apify.com",),
            withheld=("password", "proxyPassword", "apiToken", "token", "apiKey"),
            research_bounds={"get_dataset_items": 50, "get_storage_record": 1},
            response_bytes=2_000_000,
        ),
        connects_by="key",
        who_signed_in=None,
        reads="your account, Actor schemas, tasks, run status and selected output storage",
        may_change="Uses the configured research allocation to retrieve stored outputs",
        key_help=KeyHelp(
            "Copy an Apify token with access to the tasks and outputs you need. "
            "This connection does not launch arbitrary Actors.",
            "https://console.apify.com/settings/integrations",
        ),
        key_check=KeyCheck("get_user", account=("data.id",)),
        free=(
            "get_user",
            "search_actors",
            "get_actor",
            "get_default_build",
            "list_tasks",
            "get_task",
            "get_task_input",
            "list_runs",
            "get_run",
            "get_dataset",
            "list_storage_entries",
        ),
        caps=tuple(
            Cap(action, "limit", 50)
            for action in (
                "search_actors",
                "list_tasks",
                "list_runs",
                "get_dataset_items",
                "list_storage_entries",
            )
        ),
        only_listed=True,
    ),
    App(
        id="bright_data",
        name="Bright Data",
        what="Search or read public websites",
        shelf="research",
        route=ApiRoute(
            "https://api.brightdata.com",
            hosts=("api.brightdata.com",),
            research_bounds={"serp_search": 1, "read_public_page": 1},
            response_bytes=2_000_000,
        ),
        connects_by="key",
        who_signed_in=None,
        reads="your customer identity, selected product zone and public web results",
        may_change="Uses the selected zone and configured research allocation",
        key_help=KeyHelp(
            "Use an API key permitted to read your zones. Choose an existing SERP or Web "
            "Unlocker zone; Atlas verifies its product and active state.",
            "https://brightdata.com/cp/setting/users",
        ),
        settings=(
            AppSetting(
                "zone",
                "Zone name",
                "An existing active zone in your account.",
                "text",
                "with_key",
                identity=True,
            ),
            AppSetting(
                "product",
                "Product",
                "Must match that zone's product.",
                "choice",
                "with_key",
                "serp",
                (("serp", "SERP search"), ("unblocker", "Web Unlocker")),
                identity=True,
            ),
        ),
        key_check=KeyCheck("get_account", account=("customer",)),
        free=("get_account", "list_zones"),
        only_listed=True,
    ),
)
