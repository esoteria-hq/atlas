"""Reverse-proxy subpath prefixes stay intact in sign-in return URLs and WebSocket addresses."""

import pytest
from starlette.datastructures import URL

from atlas import sign_in_return
from atlas.api import ws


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
