"""Structured OAuth sign-out reasons, plain-English copy, model guidance, and repeat Google
revocation help."""

from typing import Literal

type SignOutReason = Literal[
    "revoked",
    "expired",
    "organization_policy",
    "mfa_required",
    "admin_blocked",
    "account_disabled",
    "client_invalid",
    "account_restricted",
    "provider_unavailable",
    "provider_error",
]

type RepeatRevocationMode = Literal["none", "full", "short"]

GOOGLE_SECURITY_CHECKUP_URL = "https://myaccount.google.com/security-checkup"

REPEAT_REVOCATION_WINDOW = 7 * 86400.0
REPEAT_EXPLAIN_COOLDOWN = 86400.0

GOOGLE_REPEAT_REVOCATION_FULL = (
    "Google has signed Atlas out more than once recently. This usually happens when Google's "
    "Security Checkup, third-party app limits, or a Workspace session policy revokes access. "
    f"Check {GOOGLE_SECURITY_CHECKUP_URL} to see what is removing Atlas before reconnecting."
)

GOOGLE_REPEAT_REVOCATION_SHORT = (
    "Google signed Atlas out again today. Check Google Security Checkup "
    f"({GOOGLE_SECURITY_CHECKUP_URL}) if this keeps happening."
)

_DIRECT_ERROR_REASONS: dict[str, SignOutReason] = {
    "invalid_client": "client_invalid",
    "unauthorized_client": "client_invalid",
    "temporarily_unavailable": "provider_unavailable",
    "server_error": "provider_unavailable",
    "account_restricted": "account_restricted",
    "admin_policy_enforced": "admin_blocked",
    "org_internal": "admin_blocked",
    "consent_required": "admin_blocked",
    "expired_token": "expired",
    "token_expired": "expired",
}

_DESC_MARKERS: tuple[tuple[tuple[str, ...], SignOutReason], ...] = (
    (("aadsts50076", "aadsts50079"), "mfa_required"),
    (("aadsts50057",), "account_disabled"),
    (("aadsts53003", "aadsts53000", "aadsts530032"), "organization_policy"),
    (("aadsts65001", "aadsts90094", "aadsts90095", "aadsts65004"), "admin_blocked"),
    (("aadsts70008", "aadsts700082", "aadsts700084"), "expired"),
    (("aadsts50173", "aadsts50078"), "revoked"),
    (("account restricted", "account has been restricted"), "account_restricted"),
    (("admin_policy_enforced", "org_internal"), "admin_blocked"),
    (("account has been disabled", "user is disabled", "account disabled"), "account_disabled"),
)

_REVOCATION_ERRORS = frozenset(
    {
        "invalid_grant",
        "token_revoked",
        "account_inactive",
        "not_authed",
        "invalid_auth",
        "no_refresh_token",
        "not_registered",
    }
)

_REVOCATION_DESC_MARKERS: tuple[tuple[tuple[str, ...], SignOutReason], ...] = (
    (("token has been expired or revoked", "token has been revoked"), "revoked"),
    (("mfa", "multi-factor", "two-factor"), "mfa_required"),
    (("conditional access", "reauth", "policy"), "organization_policy"),
    (("disabled", "suspended"), "account_disabled"),
)


def _match_marker(
    text: str, table: tuple[tuple[tuple[str, ...], SignOutReason], ...]
) -> SignOutReason | None:
    for markers, reason in table:
        if any(marker in text for marker in markers):
            return reason
    return None


def _classify_interaction_required(desc: str) -> SignOutReason:
    if "policy" in desc or "conditional access" in desc:
        return "organization_policy"
    if "admin" in desc:
        return "admin_blocked"
    return "mfa_required"


def _classify_revocation(provider: str, desc: str) -> SignOutReason:
    if provider == "stripe":
        return "expired"
    matched = _match_marker(desc, _REVOCATION_DESC_MARKERS)
    if matched is not None:
        return matched
    if "admin" in desc and any(word in desc for word in ("block", "consent", "approv")):
        return "admin_blocked"
    if "expired" in desc and "revoked" not in desc:
        return "expired"
    return "revoked"


def classify_oauth_sign_out(provider: str, error: str, description: str = "") -> SignOutReason:
    """Classify an OAuth refresh refusal into a structured `SignOutReason`."""
    code = error.strip().lower()
    desc = description.strip().lower()
    if code in {"invalid_client", "unauthorized_client", "temporarily_unavailable", "server_error"}:
        return _DIRECT_ERROR_REASONS[code]
    if matched := _match_marker(desc, _DESC_MARKERS):
        return matched
    if direct := _DIRECT_ERROR_REASONS.get(code):
        return direct
    if code == "interaction_required":
        return _classify_interaction_required(desc)
    if code in _REVOCATION_ERRORS:
        return _classify_revocation(provider, desc)
    return "provider_error"


_USER_TEMPLATES: dict[SignOutReason, str] = {
    "revoked": "{name} no longer accepts Atlas's sign-in.",
    "expired": "{name}'s sign-in expired. Reconnect to restore access.",
    "organization_policy": (
        "Your organization's security policy requires a fresh {name} sign-in. "
        "Reconnect to restore access."
    ),
    "mfa_required": (
        "{name} requires multi-factor verification again. Reconnect and complete verification."
    ),
    "admin_blocked": (
        "An administrator blocked Atlas's access in {name}. Ask your admin to allow Atlas, "
        "then reconnect."
    ),
    "account_disabled": (
        "This {name} account is disabled or suspended. Restore the account, then reconnect."
    ),
    "client_invalid": (
        "{name} needs a fresh sign-in because Atlas's app connection changed. "
        "Reconnect to restore access."
    ),
    "account_restricted": (
        "{name} restricted this account from using Atlas. Check your account status in {name} "
        "before trying again."
    ),
    "provider_unavailable": (
        "{name} is temporarily unavailable. Wait a moment and try again or reconnect."
    ),
    "provider_error": "{name} no longer accepts Atlas's sign-in.",
}

_MODEL_GUIDANCE_TEMPLATES: dict[SignOutReason, str] = {
    "account_restricted": (
        "{name} restricted this account: don't keep retrying or asking to reconnect until the "
        "user resolves the restriction."
    ),
    "admin_blocked": (
        "An administrator blocked Atlas in {name}: don't keep retrying or sending repeat Connect "
        "cards until an admin approves Atlas."
    ),
    "account_disabled": (
        "This {name} account is disabled: don't keep retrying until the user restores it."
    ),
    "mfa_required": "The user needs to complete multi-factor verification in {name}.",
    "organization_policy": (
        "The user's organization policy requires a fresh {name} sign-in before Atlas can read "
        "it again."
    ),
}


def user_summary(provider_name: str, reason: SignOutReason | None, *, provider: str = "") -> str:
    """Plain-English reason and next step for the user."""
    if reason == "expired" and provider == "stripe":
        return (
            f"{provider_name}'s sign-in expired because Stripe refresh tokens have a fixed "
            "lifetime. Reconnect to restore access."
        )
    template = (
        _USER_TEMPLATES.get(reason, "{name} no longer accepts Atlas's sign-in.")
        if reason
        else "{name} no longer accepts Atlas's sign-in."
    )
    return template.format(name=provider_name)


def model_guidance(provider_name: str, reason: SignOutReason | None, *, provider: str = "") -> str:
    """Short note telling the model how to respond without looping."""
    if reason == "expired" and provider == "stripe":
        return (
            "Stripe sign-ins have a fixed lifetime and periodically expire; the user needs to "
            "reconnect."
        )
    template = _MODEL_GUIDANCE_TEMPLATES.get(reason) if reason else None
    return template.format(name=provider_name) if template else ""


def repeat_google_revocation_note(mode: RepeatRevocationMode) -> str:
    """Explanation for repeated Google revocations, full once per day and short same-day."""
    if mode == "full":
        return GOOGLE_REPEAT_REVOCATION_FULL
    if mode == "short":
        return GOOGLE_REPEAT_REVOCATION_SHORT
    return ""


def stop_retrying(reason: SignOutReason | None) -> bool:
    """Whether repeated reconnect prompts will fail until an external block is lifted."""
    return reason in {"account_restricted", "admin_blocked", "account_disabled"}
