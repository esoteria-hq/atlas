"""Return callback setup details to the account owner without exposing signing credentials."""

import secrets
import uuid
from urllib.parse import urlsplit

from atlas import paths
from atlas.api.contracts.connections import MessagingSetupView
from atlas.config_file import load, section
from atlas.integrations import messaging_bindings
from atlas.integrations.public_address import address_refusal
from atlas.integrations.route_broker import NotRouted, route_broker_from_config
from atlas.integrations.tokens import load_key, load_key_secrets, save_key
from atlas.store.connections import Connection


async def connected(connection: Connection) -> MessagingSetupView:
    """Claim an opaque routed callback, or an explicitly configured standalone public origin."""
    provider = connection.provider
    route = uuid.uuid4().hex
    broker = route_broker_from_config()
    url = None
    if broker.present():
        try:
            if messaging_bindings.for_connection(connection.id):
                await broker.forget(connection.id)
            url = await broker.route(provider, route, connection.id)
        except NotRouted:
            url = None
    else:
        configured = section(load(paths.config_file()), "messaging").get("public_url")
        url = _standalone(configured, provider, route)
    messaging_bindings.save(
        messaging_bindings.Binding(connection.id, provider, route, url, connection.connected_at)
    )
    verification = None
    if provider == "whatsapp_business":
        private = load_key_secrets(connection.id)
        verification = secrets.token_urlsafe(32)
        private["verification_token"] = verification
        key = load_key(connection.id)
        if key:
            save_key(connection.id, key, secrets=private)
    instructions = (
        (
            "Set this callback URL on the selected Twilio number for incoming messages. "
            "Outbound status uses the same signed route."
        )
        if provider == "twilio"
        else (
            "Set this callback URL and verification token in your dedicated Meta app's "
            "WhatsApp webhook settings, then subscribe to messages. Reusing that app's "
            "webhook replaces its previous destination."
        )
    )
    if url is None:
        instructions = (
            "Receiving is not routed yet. Ask your Atlas operator to configure its public "
            "callback routing, then reconnect. " + instructions
        )
    return MessagingSetupView(
        callback_url=url,
        verification_token=verification,
        routed=url is not None,
        instructions=instructions,
    )


def _standalone(configured: object, provider: str, route: str) -> str | None:
    if not isinstance(configured, str):
        return None
    origin = configured.rstrip("/")
    try:
        parts = urlsplit(origin)
        if address_refusal(origin) is None and not parts.path and parts.port is None:
            return origin + f"/events/{provider}/{route}"
    except ValueError:
        return None
    return None
