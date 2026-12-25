"""Reverse-proxy subpath prefixes stay intact in sign-in return URLs and WebSocket addresses."""

import re

import pytest
from starlette.datastructures import URL

from atlas import sign_in_return
from atlas.api import ws
from atlas.sign_in_return import ActionLink, Detail, Page


def test_public_url_preserves_forwarded_prefix() -> None:
    assert (
        sign_in_return.public_url(
            {
                "x-forwarded-host": "atlas.example.com",
                "x-forwarded-proto": "https",
                "x-forwarded-prefix": "/atlas/",
            }
        )
        == "https://atlas.example.com/atlas"
    )
    assert (
        sign_in_return.public_url({"x-forwarded-host": "atlas.example.com"})
        == "https://atlas.example.com"
    )


def test_public_url_handles_standard_proxy_headers_and_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ATLAS_PUBLIC_URL", raising=False)
    assert (
        sign_in_return.public_url({"host": "atlas.example.com", "x-forwarded-proto": "https"})
        == "https://atlas.example.com"
    )
    assert (
        sign_in_return.public_url(
            {
                "host": "atlas.example.com",
                "x-forwarded-proto": "https",
                "x-forwarded-prefix": "/atlas/",
            }
        )
        == "https://atlas.example.com/atlas"
    )
    assert sign_in_return.public_url({"host": "127.0.0.1:8700"}) is None

    monkeypatch.setenv("ATLAS_PUBLIC_URL", "https://my.atlas.example/sub/")
    assert sign_in_return.public_url({"host": "127.0.0.1:8700"}) == "https://my.atlas.example/sub"


def test_socket_address_preserves_reverse_proxy_base_path() -> None:
    assert (
        ws.socket_address(URL("wss://atlas.example.com/atlas/ws"))
        == "https://atlas.example.com/atlas"
    )
    assert ws.socket_address(URL("ws://192.168.1.20:8700/ws")) == "http://192.168.1.20:8700"


@pytest.mark.parametrize(
    "bad_href",
    [
        "javascript:alert(1)",
        "JAVASCRIPT:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "vbscript:msgbox(1)",
        "//evil.example.com/phish",
        "/\\evil.example.com",
        "https://example.com/\ninjected",
        "ftp://files.example.com/a",
        "file:///etc/passwd",
        "atlas://evil",
        "atlas://connectors?x=1",
        "atlas://connectors/extra",
        "atlas://connectors#frag",
    ],
)
def test_page_blocks_unsafe_hrefs_across_action_link_and_return_href(bad_href: str) -> None:
    page = Page(
        200,
        "Check",
        "Body",
        bad_href,
        action=ActionLink("Click", bad_href),
        return_href=bad_href,
    )
    rendered = page.html()

    assert "<a " not in rendered
    assert "href=" not in rendered


def test_page_accepts_desktop_return_href_without_external_attrs() -> None:
    page = Page(
        200,
        "Google is ready",
        "priya@acme.com is connected. You can go back to Atlas.",
        kind="connected",
        eyebrow="Connected",
        provider="google",
        provider_name="Google",
        return_href="atlas://connectors",
    )
    rendered = page.html()

    assert "<a class='btn btn-primary' href='atlas://connectors'>Return to Atlas</a>" in rendered
    assert "target='_blank'" not in rendered
    assert "↗" not in rendered


def test_page_escapes_html_and_xss_in_every_field() -> None:
    payload = "<script>alert('x')</script>&\"'"
    page = Page(
        200,
        payload,
        payload,
        "https://example.com/?a=1&b='2'",
        kind="warning",
        eyebrow=payload,
        provider="custom",
        provider_name=payload,
        account=payload,
        granted=(payload,),
        missing=(payload,),
        callout_title=payload,
        callout_text=payload,
        details=(Detail(payload, payload),),
        action=ActionLink(payload, "https://example.com/?a=1&b='2'"),
        hint=payload,
    )
    rendered = page.html()

    assert "<script>" not in rendered
    assert "</script>" not in rendered
    assert "&lt;script&gt;" in rendered
    assert "href='https://example.com/?a=1&amp;b=&#x27;2&#x27;'" in rendered
    assert not re.search(r"\sstyle\s*=", rendered, re.IGNORECASE)


def test_standard_pages_preserve_contracts() -> None:
    expired = sign_in_return.EXPIRED.html()
    approved = sign_in_return.APPROVED.html()
    not_approved = sign_in_return.NOT_APPROVED.html()

    assert sign_in_return.EXPIRED.status == 400
    assert "Not connected" in expired
    assert "Sign-in link expired" in expired
    assert "This link expired or was already used. Start again from Atlas." in expired
    assert "class='node error'" in expired

    assert sign_in_return.APPROVED.status == 200
    assert "<h1>Approved</h1>" in approved
    assert (
        "Atlas is approved for your company. Your colleague can connect from Atlas now." in approved
    )
    assert "class='node'" in approved

    assert sign_in_return.NOT_APPROVED.status == 200
    assert "<h1>Not approved</h1>" in not_approved
    assert (
        "Atlas isn't approved for your company, so your colleague can't connect it yet."
        in not_approved
    )
    assert "Atlas is approved" not in not_approved
    assert "class='node warn'" in not_approved
