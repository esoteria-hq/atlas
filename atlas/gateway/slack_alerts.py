"""Telling Esoteria in the Accounts Slack channel: the webhook `ACCOUNTS_SLACK_WEBHOOK` in
`/etc/atlas/gateway-secrets.env`, which the gateway and the builder (`atlas.builder.telling`) both
post to, with Slack's control characters escaped (`escaped`). The gateway's alert never fails its
caller: with no webhook set up, or one Slack doesn't take, it goes to the gateway's log instead."""

import logging
from collections.abc import Callable, Coroutine

import httpx

SLACK_WEBHOOK = "ACCOUNTS_SLACK_WEBHOOK"

log = logging.getLogger("atlas.gateway")

type Alert = Callable[[str], Coroutine[object, object, None]]


def escaped(text: str) -> str:
    """Slack's three control characters as text, so an email can't become a mention or a link."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


async def log_only(text: str) -> None:
    """The alert where no webhook is set up: the gateway's log alone."""
    log.warning("no Slack webhook is set up: %s", text)


def slack_alert(webhook: str | None, internet: httpx.AsyncBaseTransport | None = None) -> Alert:
    """An alert posting to `webhook`, or `log_only` when there is none."""
    if not webhook:
        return log_only

    async def alert(text: str) -> None:
        try:
            async with httpx.AsyncClient(transport=internet, timeout=5) as client:
                answer = await client.post(webhook, json={"text": escaped(text)})
                answer.raise_for_status()
        except Exception as error:  # noqa: BLE001 - an alert never fails its caller
            log.warning("Slack didn't take the alert (%s): %s", error, text)

    return alert
