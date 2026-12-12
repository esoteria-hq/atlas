"""How the builder tells people on the server (`atlas.builder.builder.Tell`): the user by email
through SES (`atlas.builder.letters`), Esoteria through the Slack webhook
`ACCOUNTS_SLACK_WEBHOOK` in `/etc/atlas/gateway-secrets.env`. Either one not set up is said in
the builder's log and skipped.
"""

import logging
from typing import cast

import httpx

from atlas.builder import letters
from atlas.gateway.slack_alerts import SLACK_WEBHOOK as SLACK_WEBHOOK
from atlas.gateway.slack_alerts import escaped

log = logging.getLogger("atlas.builder")


class ServerTell:
    def __init__(
        self,
        sender: letters.Sender | None,
        slack_webhook: str | None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._sender = sender
        self._webhook = slack_webhook
        self._transport = transport
        self._ses: letters.SesClient | None = None

    def email(self, to: str, letter: letters.Letter) -> None:
        if self._sender is None:
            log.warning("no email sender is set up: %s wasn't sent %r", to, letter.subject)
            return
        letters.send(self._client(self._sender.region), self._sender, to, letter)

    def slack(self, text: str) -> None:
        if not self._webhook:
            log.info("no Slack webhook is set up: %s", text)
            return
        with httpx.Client(transport=self._transport, timeout=5) as client:
            client.post(self._webhook, json={"text": escaped(text)}).raise_for_status()

    def _client(self, region: str) -> letters.SesClient:
        if self._ses is None:
            import boto3  # pyright: ignore[reportMissingTypeStubs] - boto3 ships no type stubs

            self._ses = cast(
                letters.SesClient,
                boto3.client("sesv2", region_name=region),  # pyright: ignore[reportUnknownMemberType] - boto3 ships no type stubs
            )
        return self._ses
