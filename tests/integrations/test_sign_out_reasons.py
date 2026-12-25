"""Pure classification and copy tests for OAuth sign-out reasons."""

import pytest

from atlas.integrations.sign_out_reasons import (
    SignOutReason,
    classify_oauth_sign_out,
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
