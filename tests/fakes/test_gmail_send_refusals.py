"""Gmail refuses the next send to the one recipient a test names, once, and lets every other go."""

import base64
from email.message import EmailMessage

from tests.fakes.gmail_send_refusals import SendRefusals


def _send(to: str) -> dict[str, object]:
    message = EmailMessage()
    message["To"] = to
    message.set_content("Any thoughts?")
    return {"raw": base64.urlsafe_b64encode(message.as_bytes()).decode()}


def test_only_the_next_send_to_the_named_recipient_is_refused() -> None:
    refusals = SendRefusals()
    refusals.refuse_next_to("Sam@Globex.com", 400)

    assert refusals.refused(_send("priya@acme.com")) is None
    assert refusals.refused(_send("Sam Lee <sam@globex.com>")) == 400
    assert refusals.refused(_send("sam@globex.com")) is None
