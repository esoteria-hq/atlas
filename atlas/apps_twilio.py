"""Twilio US1 SMS for one verified account and sending number."""

from atlas.apps_entry import ApiRoute, App, AppSetting, Cap, KeyCheck, KeyHelp

TWILIO_APPS: tuple[App, ...] = (
    App(
        id="twilio",
        name="Twilio",
        what="SMS for your selected Twilio number",
        shelf="outreach",
        route=ApiRoute(
            "https://api.twilio.com/2010-04-01",
            hosts=("api.twilio.com",),
            auth="basic",
            login="api_key_sid",
            bound_parameters={"AccountSid": "account_sid", "PhoneNumber": "from_number"},
            bound_body={"From": "from_number"},
            response_bytes=2 * 1024 * 1024,
            withheld=("auth_token",),
        ),
        connects_by="key",
        reads="SMS messages and status for your selected account and number",
        may_change="The exact SMS recipient and message you approve",
        who_signed_in=None,
        key_help=KeyHelp(
            "Use a US1 Twilio API Key Secret and its SK-prefixed API Key SID. The key needs"
            " message read/send and incoming-number read permissions. Your account Auth Token"
            " separately verifies signed callbacks and is kept private. Receiving also needs"
            " the callback URL configured on your Twilio number; connecting does not change it.",
            "https://console.twilio.com/us1/account/keys-credentials/api-keys",
        ),
        settings=(
            AppSetting(
                "api_key_sid", "API Key SID", "Starts with SK.", "text", "with_key", identity=True
            ),
            AppSetting(
                "account_sid",
                "Account SID",
                "The AC-prefixed account that owns this number.",
                "text",
                "with_key",
                identity=True,
            ),
            AppSetting(
                "from_number",
                "SMS number",
                "Your Twilio-owned SMS number in E.164 format, such as +14155550100.",
                "text",
                "with_key",
                identity=True,
            ),
            AppSetting(
                "webhook_auth_token",
                "Account Auth Token",
                "Your account's private Auth Token verifies inbound and delivery callbacks."
                " It is not your API Key Secret.",
                "text",
                "with_key",
                secret=True,
            ),
        ),
        key_check=KeyCheck("get_sender"),
        free=("get_sender", "list_messages", "list_received_messages", "get_message"),
        changes=("send_message",),
        seen_by_others=("send_message",),
        caps=(Cap("list_messages", "PageSize", 50), Cap("list_received_messages", "PageSize", 50)),
        only_listed=True,
    ),
)
