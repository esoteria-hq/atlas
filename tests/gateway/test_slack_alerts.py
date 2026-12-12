"""The gateway's Accounts Slack alert (`gateway.slack_alerts`): it posts the text with Slack's
control characters escaped, and never fails its caller: with no webhook, a webhook that isn't a
URL, or Slack not answering, the alert goes to the gateway's log instead."""

import asyncio
import json
import logging

import httpx
import pytest

from atlas.gateway.slack_alerts import slack_alert

HOOK = "https://hooks.slack.com/services/T0/B0/accounts"


def test_the_alert_is_posted_with_slacks_control_characters_escaped() -> None:
    posted: list[str] = []

    def slack(request: httpx.Request) -> httpx.Response:
        posted.append(json.loads(request.content)["text"])
        return httpx.Response(200, text="ok")

    asyncio.run(slack_alert(HOOK, httpx.MockTransport(slack))("<!channel> paid & left"))

    assert posted == ["&lt;!channel&gt; paid &amp; left"]


@pytest.mark.parametrize(
    ("webhook", "answer"),
    [
        (None, None),
        ("", None),
        ("not a url at all", None),
        (HOOK, httpx.Response(500, text="no")),
        (HOOK, httpx.ConnectTimeout("slow")),
    ],
)
def test_an_alert_slack_cant_take_goes_to_the_log_and_never_fails_the_caller(
    webhook: str | None,
    answer: httpx.Response | Exception | None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def slack(request: httpx.Request) -> httpx.Response:
        if isinstance(answer, Exception):
            raise answer
        return answer or httpx.Response(200)

    with caplog.at_level(logging.WARNING, logger="atlas.gateway"):
        asyncio.run(slack_alert(webhook, httpx.MockTransport(slack))("sub_2 paid twice"))

    assert any("sub_2 paid twice" in record.getMessage() for record in caplog.records)
