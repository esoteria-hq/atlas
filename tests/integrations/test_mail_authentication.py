"""Whether an email passes sender authentication, read from the receiving server's
Authentication-Results header as Gmail and Exchange Online write it."""

import pytest

from atlas.integrations.mail_authentication import passes, verdict

GMAIL_PASS = (
    "mx.google.com; dkim=pass header.i=@acme.com header.s=s1 header.b=abc; "
    "spf=pass (google.com: domain of buyer@acme.com designates 192.0.2.1 as permitted sender) "
    "smtp.mailfrom=buyer@acme.com; dmarc=pass (p=REJECT sp=REJECT dis=NONE) header.from=acme.com"
)
EXCHANGE_PASS = (
    "spf=pass (sender IP is 192.0.2.1) smtp.mailfrom=contoso.com; dkim=pass (signature was "
    "verified) header.d=contoso.com;dmarc=pass action=none header.from=contoso.com;"
    "compauth=pass reason=100"
)


@pytest.mark.parametrize(
    ("results", "sender", "verdict"),
    [
        (GMAIL_PASS, "Buyer <buyer@acme.com>", True),
        (EXCHANGE_PASS, "kofi@contoso.com", True),
        ("mx.google.com; dkim=pass header.i=@mail.acme.com; spf=none", "buyer@acme.com", True),
        ("mx.google.com; spf=pass smtp.mailfrom=bounce@acme.com", "buyer@acme.com", True),
        (
            "mx.google.com; spf=pass smtp.mailfrom=x@spoof.example; "
            "dmarc=fail header.from=acme.com",
            "buyer@acme.com",
            False,
        ),
        ("mx.google.com; dkim=pass header.i=@spoof.example", "buyer@acme.com", False),
        ("mx.google.com; spf=softfail smtp.mailfrom=buyer@acme.com", "buyer@acme.com", False),
        ("spf=fail smtp.mailfrom=contoso.com; compauth=fail reason=000", "a@contoso.com", False),
    ],
)
def test_a_message_passes_on_dmarc_or_a_check_for_its_own_domain(
    results: str, sender: str, verdict: bool
) -> None:
    assert passes(results, sender) is verdict


def test_mail_with_no_results_passes_only_as_the_users_own() -> None:
    assert passes("", "rep@acme.com", own="rep@acme.com") is True
    assert passes("", "buyer@acme.com", own="rep@acme.com") is False
    assert passes("", "buyer@acme.com") is False


@pytest.mark.parametrize(
    ("results", "sender", "said"),
    [
        (GMAIL_PASS, "Buyer <buyer@acme.com>", "passed"),
        ("mx.google.com; dmarc=fail header.from=acme.com", "buyer@acme.com", "failed"),
        ("", "buyer@acme.com", "unchecked"),
        ("", "Sam <sam@acme.com>", "own"),
    ],
)
def test_a_verdict_tells_a_check_that_failed_from_one_never_made(
    results: str, sender: str, said: str
) -> None:
    assert verdict(results, sender, own="sam@acme.com") == said
