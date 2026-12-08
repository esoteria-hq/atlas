"""P2-D3: Self-hosted connector parity (localhost redirect URI normalization and actionable OAuth
error messages)."""

from __future__ import annotations

from atlas import sign_in_return
from atlas.api.custom_mcp_handlers import oauth_error_message
from atlas.integrations.oauth import OAuthError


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


def test_oauth_error_message_preserves_actionable_self_hosted_guidance() -> None:
    cimd = oauth_error_message(OAuthError("no_client_description", "CIMD missing"))
    assert "HTTPS public URL" in cimd
    assert "Bearer token" in cimd

    no_reg = oauth_error_message(OAuthError("no_registration", "No DCR"))
    assert "Bearer token" in no_reg

    described = oauth_error_message(OAuthError("invalid_client", "Redirect URI not allowed."))
    assert described == "Redirect URI not allowed."
