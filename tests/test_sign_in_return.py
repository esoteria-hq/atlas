"""Reverse-proxy subpath prefixes stay intact in sign-in return URLs and WebSocket addresses."""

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


def test_socket_address_preserves_reverse_proxy_base_path() -> None:
    assert (
        ws.socket_address(URL("wss://atlas.example.com/atlas/ws"))
        == "https://atlas.example.com/atlas"
    )
    assert ws.socket_address(URL("ws://192.168.1.20:8700/ws")) == "http://192.168.1.20:8700"
