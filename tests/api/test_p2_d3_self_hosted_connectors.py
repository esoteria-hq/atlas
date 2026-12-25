"""P2-D3: Self-hosted connector parity (localhost redirect URI normalization and actionable OAuth
error messages)."""

from __future__ import annotations

from atlas import sign_in_return


def test_own_app_return_normalizes_loopback_to_localhost() -> None:
    assert sign_in_return.own_app_return("http://127.0.0.1:8700") == (
        "http://localhost:8700/oauth/callback"
    )
    assert sign_in_return.own_app_return("http://[::1]:8700") == (
        "http://localhost:8700/oauth/callback"
    )
    assert sign_in_return.own_app_return("https://atlas.example.com") == (
        "https://atlas.example.com/oauth/callback"
    )
