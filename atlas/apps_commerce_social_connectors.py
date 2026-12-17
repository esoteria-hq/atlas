"""Commerce and social connectors: Square and Instagram."""

from atlas.apps_entry import ApiRoute, App, AppSetting, Cap, KeyCheck, KeyHelp

# Shelf is "automation" so Square dispatches through SearchAppActions/RunAppAction (mapped to the
# Finance UI tab in work_areas/connector-categories) while only_listed=True blocks unlisted actions.
SQUARE_APP: App = App(
    id="square",
    name="Square",
    what="Payments, orders, catalog items, customers and invoices",
    shelf="automation",
    route=ApiRoute(
        base="https://connect.squareup.com/v2",
        hosts=("connect.squareup.com", "connect.squareupsandbox.com"),
        auth="bearer",
        response_bytes=2 * 1024 * 1024,
        withheld=("access_token", "token", "authorization"),
    ),
    connects_by="key",
    reads="your Square locations, payments, orders, catalog items, customers, and invoices",
    may_change="Invoices, payment links, and catalog item updates, only on your explicit approval",
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "In the Square Developer Console, open your application, copy a Personal Access Token"
            " (or Sandbox Access Token for testing) under Credentials, and select the matching"
            " Production or Sandbox environment."
        ),
        link="https://developer.squareup.com/docs/build-basics/access-tokens",
    ),
    settings=(
        AppSetting(
            "environment",
            "Square environment",
            "Choose Production for live merchant data or Sandbox for testing.",
            "choice",
            "with_key",
            default="production",
            choices=(
                ("production", "Production (connect.squareup.com)"),
                ("sandbox", "Sandbox (connect.squareupsandbox.com)"),
            ),
            identity=True,
        ),
    ),
    key_check=KeyCheck("list_locations", account=("locations.0.id",)),
    free=(
        "list_locations",
        "get_location",
        "list_payments",
        "search_orders",
        "list_catalog_items",
        "list_customers",
        "list_invoices",
    ),
    changes=(
        "create_invoice",
        "create_payment_link",
        "update_catalog_item",
    ),
    seen_by_others=(
        "create_invoice",
        "create_payment_link",
        "update_catalog_item",
    ),
    caps=(
        Cap("list_payments", "limit", 100),
        Cap("search_orders", "limit", 100),
        Cap("list_customers", "limit", 100),
        Cap("list_invoices", "limit", 100),
    ),
    only_listed=True,
)

INSTAGRAM_APP: App = App(
    id="instagram",
    name="Instagram",
    what="Instagram profile, media, insights, comments and stories",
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
        "your Instagram Business account profile, published media, media insights, comments,"
        " and active stories"
    ),
    may_change="Published media posts and comment replies, only on your explicit approval",
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "In Meta Business Settings -> System Users, generate a Graph API access token with"
            " instagram_basic, instagram_manage_insights, instagram_manage_comments, and"
            " instagram_content_publish permissions, then paste it alongside your numeric"
            " Instagram Business Account ID."
        ),
        link="https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/overview",
    ),
    settings=(
        AppSetting(
            "ig_account_id",
            "Instagram Business Account ID",
            "Your numeric Instagram Business Account ID, for example 17841405309211844.",
            "text",
            "with_key",
            identity=True,
        ),
    ),
    key_check=KeyCheck("get_account", account=("id",)),
    free=(
        "get_account",
        "list_media",
        "get_media",
        "get_media_insights",
        "list_comments",
        "list_stories",
    ),
    changes=(
        "publish_media",
        "reply_to_comment",
    ),
    seen_by_others=(
        "publish_media",
        "reply_to_comment",
    ),
    caps=(
        Cap("list_media", "limit", 100),
        Cap("list_comments", "limit", 100),
        Cap("list_stories", "limit", 100),
    ),
    only_listed=True,
)

COMMERCE_SOCIAL_CONNECTOR_APPS: tuple[App, ...] = (
    SQUARE_APP,
    INSTAGRAM_APP,
)
