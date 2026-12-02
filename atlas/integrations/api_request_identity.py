"""Bind outbound API idempotency headers to the exact reviewed logical action."""

import hashlib
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar

from atlas.integrations.errors import ProviderError

_connection: ContextVar[str | None] = ContextVar("reviewed_api_connection", default=None)
_whatsapp_recipient: ContextVar[str] = ContextVar("verified_whatsapp_window", default="")
_reviewed: ContextVar[str | None] = ContextVar("reviewed_api_action", default=None)


@contextmanager
def exact_call(
    card_id: str, connection_id: str = "", *, whatsapp_recipient: str = ""
) -> Generator[None]:
    """Keep one private request identity for identical retries of a reviewed action."""
    recipient = _whatsapp_recipient.set(whatsapp_recipient)
    connection = _connection.set(connection_id)
    token = _reviewed.set("atlas-" + hashlib.sha256(card_id.encode()).hexdigest())
    try:
        yield
    finally:
        _reviewed.reset(token)
        _connection.reset(connection)
        _whatsapp_recipient.reset(recipient)


def idempotency_key() -> str:
    """Refuse sends without an exact action identity; never generate one per HTTP retry."""
    key = _reviewed.get()
    if key is None:
        raise ProviderError(
            "not_allowed", "This outbound request requires its exact reviewed action."
        )
    return key


def connection_id() -> str:
    """The selected connection for the exact reviewed action, never a model-supplied route."""
    identifier = _connection.get()
    if not identifier:
        raise ProviderError("not_allowed", "Select the exact connected account before sending.")
    return identifier


def whatsapp_recipient() -> str:
    """The recipient whose inbound service window the trusted caller verified for this send."""
    return _whatsapp_recipient.get()
