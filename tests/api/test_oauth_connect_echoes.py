"""Self-reconnect OAuth access-granted alert emails are suppressed as echoes only when the
sender, wording, account, and timing all match."""

from contextlib import closing

import pytest

from atlas.api import oauth_connect_echoes
from atlas.integrations.mail_types import MailAddress, MailHeaders, MailMessage, MailThread
from atlas.store import connections, db

CONNECTED_AT = 1_797_605_669.0


def _alert(
    sender: str,
    subject: str,
    body: str,
    *,
    received: float = CONNECTED_AT + 120.0,
    to: tuple[MailAddress, ...] = (),
    authentication: str = "",
) -> tuple[MailHeaders, MailThread]:
    header = MailHeaders(
        provider_id="msg-1",
        message_id="<msg-1@example.com>",
        thread_id="thread-1",
        received=received,
        subject=subject,
        sender=MailAddress(sender),
        to=to,
        authentication_results=authentication,
    )
    thread = MailThread(
        thread_id="thread-1",
        subject=subject,
        messages=[
            MailMessage(
                message_id="msg-1",
                sender=sender,
                to=", ".join(addr.address for addr in to),
                cc="",
                date="",
                subject=subject,
                text=body,
                attachments=[],
                authentication=authentication,
            )
        ],
    )
    return header, thread


@pytest.mark.parametrize(
    ("subject", "body", "offset"),
    [
        ("Security alert", "Atlas was granted access to your Google Account.", 0.0),
        (
            "Security alert",
            "Atlas was granted access to your Google Account\n"
            "If you didn't grant access, you should check this activity.",
            180.0,
        ),
        (
            "Security alert",
            "You allowed Atlas access to some of your Google Account data.",
            -60.0,
        ),
        ("Security alert", "Atlas now has access to your Google Account.", 900.0),
    ],
)
def test_google_atlas_oauth_grant_within_window_is_an_echo(
    subject: str, body: str, offset: float
) -> None:
    with closing(db.connect()) as database:
        google = connections.save_connection(
            database,
            provider="google",
            address="vivek@acme.com",
            name="Vivek",
            scopes=(),
            now=CONNECTED_AT,
        )
        header, thread = _alert(
            "no-reply@accounts.google.com",
            subject,
            body,
            received=CONNECTED_AT + offset,
        )
        assert oauth_connect_echoes.is_oauth_connect_alert(database, google, header, thread) is True


@pytest.mark.parametrize(
    ("subject", "body"),
    [
        (
            "[GitHub] A third-party OAuth application has been added to your account",
            "Hey vivek,\n\nA third-party OAuth application (Atlas) with read:user, repo scopes "
            "was recently authorized to access your account.",
        ),
        (
            "[GitHub] A third-party GitHub Application has been added to your account",
            "A third-party GitHub Application (Atlas) was recently authorized to access your "
            "account.",
        ),
        (
            "[GitHub] Atlas has been added to your account",
            "Atlas was recently authorized to access your GitHub account.",
        ),
    ],
)
def test_github_atlas_oauth_grant_within_window_is_an_echo(subject: str, body: str) -> None:
    with closing(db.connect()) as database:
        mailbox = connections.save_connection(
            database,
            provider="google",
            address="vivek@acme.com",
            name="Vivek",
            scopes=(),
            now=CONNECTED_AT - 86_400.0,
        )
        connections.save_connection(
            database,
            provider="github",
            address="vivek",
            name="Vivek",
            scopes=(),
            now=CONNECTED_AT,
        )
        header, thread = _alert(
            "noreply@github.com",
            subject,
            body,
            received=CONNECTED_AT + 90.0,
        )
        assert (
            oauth_connect_echoes.is_oauth_connect_alert(database, mailbox, header, thread) is True
        )


@pytest.mark.parametrize(
    ("sender", "subject", "body", "offset"),
    [
        ("no-reply@accounts.google.com", "Security alert", "New sign-in on Mac", 30.0),
        (
            "no-reply@accounts.google.com",
            "Security alert",
            "A new passkey was added to your Google Account.",
            30.0,
        ),
        (
            "no-reply@accounts.google.com",
            "Security alert",
            "Your password was changed.",
            30.0,
        ),
        (
            "no-reply@accounts.google.com",
            "Security alert",
            "Notion was granted access to your Google Account.",
            30.0,
        ),
        (
            "no-reply@accounts.google.com",
            "Security alert",
            "Atlassian was granted access to your Google Account.",
            30.0,
        ),
        (
            "no-reply@accounts.google.com",
            "Security alert",
            "Super Atlas was granted access to your Google Account.",
            30.0,
        ),
        (
            "no-reply@accounts.google.com",
            "Security alert",
            "Atlas was granted access to your Google Account.",
            901.0,
        ),
        (
            "no-reply@accounts.google.com",
            "Security alert",
            "Atlas was granted access to your Google Account.",
            -901.0,
        ),
        (
            "noreply@github.com",
            "[GitHub] A third-party OAuth application has been added to your account",
            "A third-party OAuth application (Linear) with repo scopes was recently authorized "
            "to access your account.",
            30.0,
        ),
        (
            "noreply@github.com",
            "[GitHub] A third-party OAuth application has been added to your account",
            "A third-party OAuth application (Atlas CLI) with repo scopes was recently authorized "
            "to access your account.",
            30.0,
        ),
        (
            "noreply@github.com",
            "[GitHub] A new public key was added to your account",
            "An SSH key was added to your account.",
            30.0,
        ),
        (
            "noreply@github.com",
            "[GitHub] A third-party OAuth application has been added to your account",
            "A third-party OAuth application (Atlas) was recently authorized to access your "
            "account.",
            901.0,
        ),
        (
            "alerts@evil.example",
            "Security alert",
            "Atlas was granted access to your Google Account.",
            30.0,
        ),
    ],
)
def test_non_matching_or_out_of_window_security_alerts_are_never_suppressed(
    sender: str, subject: str, body: str, offset: float
) -> None:
    with closing(db.connect()) as database:
        google = connections.save_connection(
            database,
            provider="google",
            address="vivek@acme.com",
            name="Vivek",
            scopes=(),
            now=CONNECTED_AT,
        )
        connections.save_connection(
            database,
            provider="github",
            address="vivek",
            name="Vivek",
            scopes=(),
            now=CONNECTED_AT,
        )
        header, thread = _alert(sender, subject, body, received=CONNECTED_AT + offset)
        assert (
            oauth_connect_echoes.is_oauth_connect_alert(database, google, header, thread) is False
        )


def test_google_alert_does_not_suppress_for_a_different_google_address() -> None:
    with closing(db.connect()) as database:
        other = connections.save_connection(
            database,
            provider="google",
            address="other@acme.com",
            name="Other",
            scopes=(),
            now=CONNECTED_AT - 86_400.0,
        )
        connections.save_connection(
            database,
            provider="google",
            address="vivek@acme.com",
            name="Vivek",
            scopes=(),
            now=CONNECTED_AT,
        )
        header, thread = _alert(
            "no-reply@accounts.google.com",
            "Security alert",
            "Atlas was granted access to your Google Account.",
            received=CONNECTED_AT + 30.0,
        )
        assert oauth_connect_echoes.is_oauth_connect_alert(database, other, header, thread) is False


def test_failed_authentication_security_alert_is_not_suppressed() -> None:
    with closing(db.connect()) as database:
        google = connections.save_connection(
            database,
            provider="google",
            address="vivek@acme.com",
            name="Vivek",
            scopes=(),
            now=CONNECTED_AT,
        )
        header, thread = _alert(
            "no-reply@accounts.google.com",
            "Security alert",
            "Atlas was granted access to your Google Account.",
            received=CONNECTED_AT + 30.0,
            authentication="mx.google.com; dkim=fail header.i=@accounts.google.com; dmarc=fail",
        )
        assert (
            oauth_connect_echoes.is_oauth_connect_alert(database, google, header, thread) is False
        )
