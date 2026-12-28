"""Sign-in emails and links stay inside one registrant's public or private suffix boundary."""

import pytest

from atlas.sign_in_mail import site_domain


@pytest.mark.parametrize(
    "origin",
    [
        "https://com.cn",
        "https://co.id",
        "https://github.io",
        "http://127.0.0.1",
        "http://[::1]",
        "https://mail.gmail.com",
        "https://login.live.com",
        "not a website",
    ],
)
def test_a_shared_suffix_ip_or_free_mail_site_has_no_sign_in_domain(origin: str) -> None:
    assert site_domain(origin) is None


@pytest.mark.parametrize(
    ("origin", "domain"),
    [
        ("https://app.bücher.de", "xn--bcher-kva.de"),
        ("https://app.xn--bcher-kva.de", "xn--bcher-kva.de"),
        ("https://app.acme-widgets.example", "acme-widgets.example"),
    ],
)
def test_origin_hosts_are_canonicalized_before_finding_the_domain(origin: str, domain: str) -> None:
    assert site_domain(origin) == domain
