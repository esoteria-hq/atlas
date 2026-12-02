"""Selected AgentMail inboxes and user-scoped Glean tenant knowledge."""

from atlas.apps_entry import ApiRoute, App, AppSetting, Cap, KeyCheck, KeyHelp

_MAIL_READS = (
    "get_inbox",
    "list_threads",
    "search_threads",
    "get_thread",
    "list_messages",
    "search_messages",
    "get_message",
    "list_drafts",
    "get_draft",
)

MAIL_KNOWLEDGE_API_APPS: tuple[App, ...] = (
    App(
        id="agentmail",
        name="AgentMail",
        what="Email for your selected agent inbox",
        shelf="outreach",
        route=ApiRoute(
            "https://api.agentmail.to/v0",
            hosts=("api.agentmail.to", "api.agentmail.eu"),
            region_bases={
                "us": "https://api.agentmail.to/v0",
                "eu": "https://api.agentmail.eu/v0",
            },
            bound_parameters={"inbox_id": "inbox"},
            response_bytes=2 * 1024 * 1024,
            idempotent_actions=("send_message", "reply_message"),
        ),
        connects_by="key",
        reads="your selected inbox, its messages, threads and drafts",
        may_change="Unscheduled drafts and the exact email messages you approve",
        who_signed_in=None,
        key_help=KeyHelp(
            "Use an AgentMail API key permitted to read your selected inbox. Read-only keys"
            " work for reading. Drafting and sending need their own permissions. Choose the"
            " inbox's region and paste its exact Inbox ID from the AgentMail console.",
            "https://console.agentmail.to",
        ),
        settings=(
            AppSetting(
                "region",
                "Region",
                "Where this inbox is hosted.",
                "choice",
                "with_key",
                "us",
                (("us", "US"), ("eu", "EU")),
                identity=True,
            ),
            AppSetting(
                "inbox",
                "Inbox ID",
                "The exact Inbox ID from AgentMail. Connect another inbox separately.",
                "text",
                "with_key",
                identity=True,
            ),
        ),
        key_check=KeyCheck(
            "get_inbox", account=("inbox_id",), matches_settings={"inbox_id": "inbox"}
        ),
        free=_MAIL_READS,
        changes=("create_draft", "update_draft", "send_message", "reply_message"),
        seen_by_others=("send_message", "reply_message"),
        caps=tuple(
            Cap(action, "limit", 50)
            for action in (
                "list_threads",
                "search_threads",
                "list_messages",
                "search_messages",
                "list_drafts",
            )
        ),
        only_listed=True,
    ),
    App(
        id="glean",
        name="Glean",
        what="Search knowledge your Glean account can read",
        shelf="docs",
        route=ApiRoute(
            "https://tenant-be.glean.com/rest/api/v1",
            hosts=(),
            tenant_setting="tenant",
            response_bytes=2 * 1024 * 1024,
        ),
        connects_by="key",
        reads="search results, documents and people permitted by your Glean user token",
        may_change=None,
        who_signed_in=None,
        key_help=KeyHelp(
            "Use a Glean USER token for your own identity with SEARCH, DOCUMENTS and the"
            " people-read scope your tenant requires. GLOBAL tokens and act-as are unsupported."
            " Expired or changed token permissions need reconnecting.",
            "https://developers.glean.com/api-info/client/authentication/glean-issued",
        ),
        settings=(
            AppSetting(
                "tenant",
                "Glean backend",
                "Exact backend origin from Admin > About Glean, for example"
                " https://acme-be.glean.com. Custom domains are not supported.",
                "text",
                "with_key",
                identity=True,
            ),
        ),
        key_check=KeyCheck("get_self", account=("results.0.obfuscatedId",)),
        free=("get_self", "search", "get_documents", "get_people", "find_people"),
        caps=(Cap("search", "pageSize", 50), Cap("find_people", "pageSize", 50)),
        only_listed=True,
    ),
)
