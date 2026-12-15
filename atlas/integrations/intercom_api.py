"""Live Intercom REST API connector definition with US, EU, and AU regional routing."""

from atlas.apps_entry import ApiRoute, App, AppSetting, Cap, KeyCheck, KeyHelp

INTERCOM_APP: App = App(
    id="intercom",
    name="Intercom",
    what="Your customers' conversations and help articles",
    shelf="crm",
    route=ApiRoute(
        base="https://api.intercom.io",
        hosts=("api.intercom.io", "api.eu.intercom.io", "api.au.intercom.io"),
        auth="bearer",
        headers={"Intercom-Version": "2.11", "Accept": "application/json"},
        withheld=("access_token", "token"),
        region_bases={
            "us": "https://api.intercom.io",
            "eu": "https://api.eu.intercom.io",
            "au": "https://api.au.intercom.io",
        },
        response_bytes=2 * 1024 * 1024,
    ),
    connects_by="key",
    reads="your customers' conversations, contacts, companies, admins and help articles",
    may_change="Conversation replies, contact notes and help articles you approve",
    who_signed_in=None,
    key_help=KeyHelp(
        "In the Intercom Developer Hub, open your workspace app, go to Authentication,"
        " and copy the Access Token.",
        "https://developers.intercom.com/docs/build-an-integration/learn-more/authentication/",
    ),
    key_check=KeyCheck("get_me", account=("app.id_code", "id")),
    settings=(
        AppSetting(
            "region",
            "Intercom region",
            "Your Intercom workspace data hosting region (US, EU, or AU).",
            "choice",
            "with_key",
            default="us",
            choices=(
                ("us", "US (api.intercom.io)"),
                ("eu", "EU (api.eu.intercom.io)"),
                ("au", "AU (api.au.intercom.io)"),
            ),
            identity=True,
        ),
    ),
    switched_off=None,
    free=(
        "get_me",
        "list_conversations",
        "get_conversation",
        "search_conversations",
        "search_contacts",
        "get_contact",
        "list_companies",
        "list_articles",
        "get_article",
        "list_admins",
    ),
    changes=("reply_conversation", "create_note", "create_article"),
    seen_by_others=("reply_conversation", "create_article"),
    caps=(
        Cap("list_conversations", "per_page", 50),
        Cap("list_companies", "per_page", 50),
        Cap("list_articles", "per_page", 50),
    ),
    only_listed=True,
)
