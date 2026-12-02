"""WhatsApp Business Cloud API for one verified WABA, phone and dedicated Meta app."""

from atlas.apps_entry import ApiRoute, App, AppSetting, Cap, KeyCheck, KeyHelp

WHATSAPP_APPS: tuple[App, ...] = (
    App(
        id="whatsapp_business",
        name="WhatsApp Business",
        what="Messages for your business phone",
        shelf="outreach",
        route=ApiRoute(
            "https://graph.facebook.com/v26.0",
            hosts=("graph.facebook.com",),
            bound_parameters={"waba_id": "waba", "phone_id": "phone"},
            response_bytes=2_000_000,
        ),
        connects_by="key",
        who_signed_in=None,
        reads="your selected WABA, phone, approved templates and received callback evidence",
        may_change="The exact business text or approved template message you review",
        key_help=KeyHelp(
            "Use a system-user token with WhatsApp business management and messaging access. "
            "Use a Meta app dedicated to this phone connection, subscribed to this WABA. "
            "Its App Secret verifies callbacks and stays private. Configure the callback "
            "after connecting.",
            "https://developers.facebook.com/apps/",
        ),
        settings=(
            AppSetting(
                "waba",
                "WhatsApp Business Account ID",
                "The WABA that owns this phone.",
                "text",
                "with_key",
                identity=True,
            ),
            AppSetting(
                "phone",
                "Phone Number ID",
                "The numeric API ID, not the displayed phone number.",
                "text",
                "with_key",
                identity=True,
            ),
            AppSetting(
                "app_id",
                "Meta App ID",
                "An app dedicated to this phone connection.",
                "text",
                "with_key",
                identity=True,
            ),
            AppSetting(
                "app_secret",
                "Meta App Secret",
                "Used only to verify this app and signed callbacks.",
                "text",
                "with_key",
                secret=True,
            ),
        ),
        key_check=KeyCheck("list_phone_numbers"),
        free=("list_phone_numbers", "list_templates"),
        changes=("send_text", "send_template"),
        seen_by_others=("send_text", "send_template"),
        caps=(Cap("list_templates", "limit", 50),),
        only_listed=True,
    ),
)
