"""Pure classification and copy tests for OAuth sign-out reasons."""

import pytest

from atlas.integrations.sign_out_reasons import (
    GOOGLE_SECURITY_CHECKUP_URL,
    SignOutReason,
    classify_oauth_sign_out,
    model_guidance,
    repeat_google_revocation_note,
    stop_retrying,
    user_summary,
)


@pytest.mark.parametrize(
    ("provider", "error", "description", "expected"),
    [
        ("google", "invalid_grant", "Token has been expired or revoked.", "revoked"),
        ("google", "invalid_grant", "Account Restricted", "account_restricted"),
        ("google", "invalid_grant", "The user account has been disabled.", "account_disabled"),
        ("google", "admin_policy_enforced", "", "admin_blocked"),
        ("microsoft", "invalid_grant", "AADSTS50076: MFA is required", "mfa_required"),
        ("microsoft", "interaction_required", "AADSTS50079: Enroll MFA", "mfa_required"),
        (
            "microsoft",
            "invalid_grant",
            "AADSTS50057: The user account is disabled.",
            "account_disabled",
        ),
        (
            "microsoft",
            "invalid_grant",
            "AADSTS53003: Access blocked by Conditional Access",
            "organization_policy",
        ),
        ("microsoft", "invalid_grant", "AADSTS53000: Device not compliant", "organization_policy"),
        ("microsoft", "invalid_grant", "AADSTS65001: Consent missing", "admin_blocked"),
        ("microsoft", "consent_required", "AADSTS90094: Admin approval required", "admin_blocked"),
        ("microsoft", "invalid_grant", "AADSTS90095: Admin consent needed", "admin_blocked"),
        ("microsoft", "invalid_grant", "AADSTS70008: Refresh token expired", "expired"),
        ("stripe", "invalid_grant", "Refresh token expired", "expired"),
        ("hubspot", "invalid_client", "Client credentials invalid", "client_invalid"),
        ("slack", "unauthorized_client", "", "client_invalid"),
        ("google", "temporarily_unavailable", "", "provider_unavailable"),
        ("notion", "unknown_weird_error", "", "provider_error"),
    ],
)
def test_classify_oauth_sign_out(
    provider: str, error: str, description: str, expected: SignOutReason
) -> None:
    assert classify_oauth_sign_out(provider, error, description) == expected


def test_account_restricted_and_stripe_guidance_and_repeat_google_copy() -> None:
    assert "don't keep retrying" in model_guidance("Google", "account_restricted").lower()
    assert stop_retrying("account_restricted") is True
    assert stop_retrying("admin_blocked") is True
    assert stop_retrying("account_disabled") is True
    assert stop_retrying("revoked") is False

    stripe_copy = user_summary("Stripe", "expired", provider="stripe")
    assert "fixed lifetime" in stripe_copy.lower()
    assert "fixed lifetime" in model_guidance("Stripe", "expired", provider="stripe").lower()

    full = repeat_google_revocation_note("full")
    short = repeat_google_revocation_note("short")
    assert GOOGLE_SECURITY_CHECKUP_URL in full
    assert GOOGLE_SECURITY_CHECKUP_URL in short
    assert len(short) < len(full)
    assert repeat_google_revocation_note("none") == ""
