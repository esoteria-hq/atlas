"""Microsoft Entra (Azure AD) AADSTS sign-in error classification into plain-English guidance."""

import re
from dataclasses import dataclass
from typing import Literal

type MicrosoftErrorKind = Literal[
    "admin_consent",
    "work_vs_personal",
    "conditional_access",
    "account_blocked",
]


@dataclass(frozen=True)
class MicrosoftDiagnosis:
    """Structured diagnosis of a Microsoft Entra OAuth refusal."""

    kind: MicrosoftErrorKind
    code: str
    summary: str
    needs_admin_consent: bool
    single_app_fallback: bool


_AADSTS_CODE = re.compile(r"\b(AADSTS\d+)\b", re.IGNORECASE)

_ADMIN_APPROVAL_DEFAULT = (
    "Not connected: your company's IT admin needs to approve Atlas first. Send them this link;"
    " once they approve, connect again from Atlas."
)

# Real Microsoft Entra AADSTS codes mapped to (category, plain-English user summary).
AADSTS_CODES: dict[str, tuple[MicrosoftErrorKind, str]] = {
    # Admin consent / tenant enterprise app approval
    "AADSTS90094": ("admin_consent", _ADMIN_APPROVAL_DEFAULT),
    "AADSTS900941": (
        "admin_consent",
        "Not connected: your company's IT admin needs to approve Atlas first because your"
        " organization requires admin review for these permissions. Send them this link; once"
        " they approve, connect again from Atlas.",
    ),
    "AADSTS90095": ("admin_consent", _ADMIN_APPROVAL_DEFAULT),
    "AADSTS65001": (
        "admin_consent",
        "Not connected: your company's IT admin needs to approve Atlas first because Atlas does"
        " not yet have permission in your organization. Send them this link; once they approve,"
        " connect again from Atlas.",
    ),
    # Microsoft returns AADSTS65004 both when a user declines consent and when they submit an
    # admin approval request on Microsoft's page.
    "AADSTS65004": (
        "admin_consent",
        "Not connected: you said no on Microsoft's page or asked your IT admin to approve Atlas."
        " If you asked, press Connect again once they have.",
    ),
    "AADSTS650052": (
        "admin_consent",
        "Not connected: your company's IT admin needs to enable the requested Microsoft 365"
        " service or approve Atlas with a narrower scope. Send them this link, or try connecting"
        " a single app.",
    ),
    "AADSTS650053": (
        "admin_consent",
        "Not connected: your organization rejected one of the Microsoft 365 permissions Atlas"
        " requested. Send your IT admin this link, or try connecting a single app.",
    ),
    "AADSTS650056": (
        "admin_consent",
        "Not connected: your organization's Microsoft setup rejected Atlas's sign-in permissions."
        " Send your IT admin this link to approve Atlas, or try connecting a single app.",
    ),
    "AADSTS650057": (
        "admin_consent",
        "Not connected: your company's IT admin needs to enable the requested Microsoft Graph"
        " permissions for Atlas. Send them this link, or try connecting a single app.",
    ),
    "AADSTS50105": (
        "admin_consent",
        "Not connected: your company's IT admin requires user assignment for Atlas in Microsoft"
        " Entra. Ask them to assign your account or approve Atlas with this link.",
    ),
    "AADSTS501051": (
        "admin_consent",
        "Not connected: your company's IT admin needs to assign Atlas to your account in"
        " Microsoft Entra. Ask them to approve Atlas with this link.",
    ),
    "AADSTS7000112": (
        "admin_consent",
        "Not connected: Atlas is disabled in your company's Microsoft Entra tenant. Ask your IT"
        " admin to re-enable and approve Atlas with this link.",
    ),
    "AADSTS500207": (
        "admin_consent",
        "Not connected: your organization restricts this Microsoft account from approving Atlas"
        " directly. Ask your IT admin to approve Atlas with this link.",
    ),
    "AADSTS900971": ("admin_consent", _ADMIN_APPROVAL_DEFAULT),
    # Work/school vs personal account or directory mismatch
    "AADSTS50020": (
        "work_vs_personal",
        "Not connected: Microsoft says this account isn't in the selected organization. Try"
        " signing in with your work or school account, or pick your personal Microsoft account"
        " instead.",
    ),
    "AADSTS500200": (
        "work_vs_personal",
        "Not connected: you signed in with a personal Microsoft account, which this resource"
        " doesn't allow. Sign in with your work or school Microsoft account instead.",
    ),
    "AADSTS500208": (
        "work_vs_personal",
        "Not connected: Microsoft doesn't recognize this email domain for that account type."
        " Check whether you need your work or school account or a personal Microsoft account.",
    ),
    "AADSTS9002331": (
        "work_vs_personal",
        "Not connected: Microsoft expects a different account type (work or school vs personal)"
        " for this sign-in. Try again and choose the matching Microsoft account.",
    ),
    "AADSTS50059": (
        "work_vs_personal",
        "Not connected: Microsoft couldn't match your account to an organization tenant. Sign in"
        " again and pick your work/school or personal Microsoft account explicitly.",
    ),
    "AADSTS700016": (
        "work_vs_personal",
        "Not connected: Microsoft couldn't find Atlas in that directory. Try signing in with your"
        " work/school or personal Microsoft account from the right organization.",
    ),
    "AADSTS50034": (
        "work_vs_personal",
        "Not connected: Microsoft couldn't find that user account in this directory. Check your"
        " email address and whether it is a work/school or personal Microsoft account.",
    ),
    "AADSTS500341": (
        "work_vs_personal",
        "Not connected: Microsoft says that account was removed from the directory. Try signing"
        " in with an active work/school or personal Microsoft account.",
    ),
    "AADSTS90002": (
        "work_vs_personal",
        "Not connected: Microsoft couldn't find that organization tenant. Check your work or"
        " school email domain and try signing in again.",
    ),
    "AADSTS900023": (
        "work_vs_personal",
        "Not connected: Microsoft didn't recognize that organization domain. Check your work or"
        " school account address and try signing in again.",
    ),
    # Conditional Access, MFA, and managed device policies
    "AADSTS53000": (
        "conditional_access",
        "Not connected: your company's Conditional Access policy requires a compliant, IT-managed"
        " device to sign in to Microsoft. Try again from a managed device or ask IT.",
    ),
    "AADSTS530003": (
        "conditional_access",
        "Not connected: your company's Conditional Access policy requires an IT-managed device to"
        " connect Microsoft. Sign in from a managed device or ask your IT admin.",
    ),
    "AADSTS53001": (
        "conditional_access",
        "Not connected: your company's Conditional Access policy requires a company-joined device"
        " to sign in to Microsoft. Try again from an approved device or ask IT.",
    ),
    "AADSTS53002": (
        "conditional_access",
        "Not connected: your company's Conditional Access policy restricts which apps can access"
        " Microsoft 365. Ask your IT admin to allow Atlas in Conditional Access.",
    ),
    "AADSTS53003": (
        "conditional_access",
        "Not connected: your company's Conditional Access policy blocked this Microsoft sign-in."
        " Ask your IT admin to allow Atlas or check your device and network requirements.",
    ),
    "AADSTS530032": (
        "conditional_access",
        "Not connected: your company's Conditional Access security policy blocked this Microsoft"
        " sign-in. Complete any required IT policy checks or ask your IT admin.",
    ),
    "AADSTS53004": (
        "conditional_access",
        "Not connected: Microsoft requires you to finish setting up multi-factor authentication"
        " (MFA) before connecting Atlas. Complete MFA setup in Microsoft, then try again.",
    ),
    "AADSTS50076": (
        "conditional_access",
        "Not connected: Microsoft requires multi-factor authentication (MFA) for this sign-in."
        " Connect again from Atlas and complete the MFA prompt.",
    ),
    "AADSTS50079": (
        "conditional_access",
        "Not connected: Microsoft requires you to enroll in multi-factor authentication (MFA)"
        " before connecting Atlas. Finish MFA enrollment in Microsoft, then try again.",
    ),
    "AADSTS50158": (
        "conditional_access",
        "Not connected: your organization's external security or MFA challenge wasn't completed."
        " Connect again from Atlas and finish the verification prompt.",
    ),
    "AADSTS500121": (
        "conditional_access",
        "Not connected: Microsoft multi-factor authentication (MFA) didn't succeed. Connect again"
        " from Atlas and approve the MFA challenge.",
    ),
    "AADSTS50097": (
        "conditional_access",
        "Not connected: your company's Conditional Access policy requires device authentication"
        " to sign in to Microsoft. Try again from a company-managed device.",
    ),
    # Locked, disabled, expired password, or revoked/expired session
    "AADSTS50053": (
        "account_blocked",
        "Not connected: Microsoft temporarily locked this account after too many sign-in"
        " attempts. Wait a few minutes or unlock your account in Microsoft, then try again.",
    ),
    "AADSTS50055": (
        "account_blocked",
        "Not connected: your Microsoft password has expired. Update your password in Microsoft,"
        " then connect again from Atlas.",
    ),
    "AADSTS50057": (
        "account_blocked",
        "Not connected: Microsoft says this account is disabled. Ask your IT admin or restore the"
        " account in Microsoft before connecting again.",
    ),
    "AADSTS50126": (
        "account_blocked",
        "Not connected: Microsoft rejected the username or password. Check your Microsoft"
        " credentials and connect again from Atlas.",
    ),
    "AADSTS50131": (
        "account_blocked",
        "Not connected: Microsoft blocked this sign-in for unusual activity. Verify your account"
        " security in Microsoft or ask IT, then try again.",
    ),
    "AADSTS50144": (
        "account_blocked",
        "Not connected: your Microsoft password has expired and must be changed. Update it in"
        " Microsoft, then connect again from Atlas.",
    ),
    "AADSTS50173": (
        "account_blocked",
        "Not connected: your Microsoft session was revoked or your password recently changed."
        " Connect again from Atlas to sign in freshly.",
    ),
    "AADSTS70000": (
        "account_blocked",
        "Not connected: Microsoft rejected the sign-in grant or session. Try connecting again"
        " from Atlas.",
    ),
    "AADSTS70008": (
        "account_blocked",
        "Not connected: your Microsoft sign-in session expired before it finished. Connect again"
        " from Atlas.",
    ),
    "AADSTS700082": (
        "account_blocked",
        "Not connected: your Microsoft sign-in expired due to inactivity. Connect again from"
        " Atlas.",
    ),
    "AADSTS700084": (
        "account_blocked",
        "Not connected: your Microsoft sign-in session expired. Connect again from Atlas.",
    ),
}


def _extract_aadsts_code(text: str) -> str | None:
    """Return the first uppercase `AADSTS<digits>` code found in `text`, or None."""
    match = _AADSTS_CODE.search(text)
    return match.group(1).upper() if match else None


def classify(error: str, description: str = "") -> MicrosoftDiagnosis | None:
    """Classify a Microsoft Entra OAuth error and description, or return None when unrecognized."""
    code = _extract_aadsts_code(description) or _extract_aadsts_code(error)
    if code is not None and (known := AADSTS_CODES.get(code)) is not None:
        kind, summary = known
        needs_admin = kind == "admin_consent"
        return MicrosoftDiagnosis(
            kind=kind,
            code=code,
            summary=summary,
            needs_admin_consent=needs_admin,
            single_app_fallback=needs_admin,
        )
    normalized = error.strip().lower()
    if normalized == "consent_required":
        return MicrosoftDiagnosis(
            kind="admin_consent",
            code=code or "consent_required",
            summary=_ADMIN_APPROVAL_DEFAULT,
            needs_admin_consent=True,
            single_app_fallback=True,
        )
    if normalized == "interaction_required":
        return MicrosoftDiagnosis(
            kind="conditional_access",
            code=code or "interaction_required",
            summary=(
                "Not connected: Microsoft requires additional security verification or Conditional"
                " Access approval. Connect again from Atlas and finish the prompt."
            ),
            needs_admin_consent=False,
            single_app_fallback=False,
        )
    return None
