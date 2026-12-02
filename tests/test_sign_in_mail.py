"""Sign-in emails and links stay inside one registrant's public or private suffix boundary."""

import pytest

from atlas.sign_in_mail import authenticated, from_site, sign_in_link, site_domain


@pytest.mark.parametrize("suffix", ["com.cn", "co.id", "github.io"])
def test_another_registrants_mail_and_links_never_match_the_page(suffix: str) -> None:
    domain = site_domain(f"https://app.victim.{suffix}")

    assert domain is not None
    assert domain == f"victim.{suffix}"
    assert not from_site(f"noreply@othercompany.{suffix}", domain)
    assert not authenticated(f"mx.google.com; dkim=pass header.d=othercompany.{suffix}", domain)
    assert not authenticated(f"mx.google.com; dmarc=pass header.from=othercompany.{suffix}", domain)
    link = sign_in_link(f"https://othercompany.{suffix}/login?token=private", "", domain)
    assert link.address is None
    assert link.elsewhere is True


@pytest.mark.parametrize("suffix", ["com.cn", "co.id", "github.io"])
def test_one_registrants_subdomains_share_sign_in_mail_and_links(suffix: str) -> None:
    domain = site_domain(f"https://app.victim.{suffix}")

    assert domain is not None
    assert domain == f"victim.{suffix}"
    assert from_site(f"noreply@mail.victim.{suffix}", domain)
    assert authenticated(f"mx.google.com; dkim=pass header.d=mail.victim.{suffix}", domain)
    address = f"https://login.victim.{suffix}/login?token=private"
    assert sign_in_link(address, "", domain).address == address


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
