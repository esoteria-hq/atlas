"""Construct bounded product requests from model inputs without exposing a proxy gateway."""

from collections.abc import Mapping
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

from atlas.integrations.errors import ProviderError
from atlas.integrations.public_address import host_refusal


def prepare(
    app: str, action: str, arguments: dict[str, Any], settings: Mapping[str, str]
) -> dict[str, Any]:
    """Bind trusted vendor fields after input validation; refuse mismatched product assets."""
    if app == "monid":
        from atlas.integrations import monid_api

        return monid_api.prepare_arguments(action, arguments)
    if app == "whatsapp_business" and action == "send_template":
        return {k: v for k, v in arguments.items() if k != "expected_components"}
    if app == "twilio" and action == "send_message":
        from atlas.integrations import api_request_identity, messaging_bindings

        binding = messaging_bindings.for_connection(api_request_identity.connection_id())
        if binding and binding.callback_url:
            arguments = {**arguments, "StatusCallback": binding.callback_url}
        return arguments
    if app != "bright_data" or action not in {"serp_search", "read_public_page"}:
        return arguments
    product = "serp" if action == "serp_search" else "unblocker"
    if settings.get("product") != product or not settings.get("zone"):
        raise ProviderError(
            "not_allowed", "This operation needs a connected zone of its own product."
        )
    if action == "serp_search":
        url = "https://www.google.com/search?" + urlencode({"q": arguments["query"]})
    else:
        url = str(arguments["url"])
        parts = urlsplit(url)
        try:
            invalid = (
                parts.port is not None or parts.username is not None or parts.password is not None
            )
        except ValueError:
            invalid = True
        secret_names = {
            "key",
            "api_key",
            "apikey",
            "token",
            "access_token",
            "auth",
            "authorization",
            "password",
            "secret",
            "signature",
        }
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.fragment
            or invalid
            or host_refusal(parts.hostname)
            or any(name.casefold() in secret_names for name, _ in parse_qsl(parts.query))
        ):
            raise ProviderError(
                "not_allowed",
                "Choose a public HTTPS page without credentials, private addresses "
                "or custom ports.",
            )
    return {"url": url, "zone": settings["zone"]}
