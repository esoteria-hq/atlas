"""Microsoft Entra AADSTS error classifier and minimal single-app scope fallback."""

from urllib.parse import parse_qsl, urlsplit

import pytest

from atlas.integrations import microsoft
from atlas.integrations.microsoft_errors import MicrosoftDiagnosis, classify

ADMIN_CONSENT_CODES = (
    "AADSTS90094",
    "AADSTS900941",
    "AADSTS90095",
    "AADSTS65001",
    "AADSTS65004",
    "AADSTS650052",
    "AADSTS650053",
    "AADSTS650056",
    "AADSTS650057",
    "AADSTS50105",
    "AADSTS501051",
    "AADSTS7000112",
    "AADSTS500207",
    "AADSTS900971",
)

WORK_VS_PERSONAL_CODES = (
    "AADSTS50020",
    "AADSTS500200",
    "AADSTS500208",
    "AADSTS9002331",
    "AADSTS50059",
    "AADSTS700016",
    "AADSTS50034",
    "AADSTS500341",
    "AADSTS90002",
    "AADSTS900023",
)

CONDITIONAL_ACCESS_CODES = (
    "AADSTS53000",
    "AADSTS530003",
    "AADSTS53001",
    "AADSTS53002",
    "AADSTS53003",
    "AADSTS530032",
    "AADSTS53004",
    "AADSTS50076",
    "AADSTS50079",
    "AADSTS50158",
    "AADSTS500121",
    "AADSTS50097",
)

ACCOUNT_BLOCKED_CODES = (
    "AADSTS50053",
    "AADSTS50055",
    "AADSTS50057",
    "AADSTS50126",
    "AADSTS50131",
    "AADSTS50144",
    "AADSTS50173",
    "AADSTS70000",
    "AADSTS70008",
    "AADSTS700082",
    "AADSTS700084",
)


@pytest.mark.parametrize("code", ADMIN_CONSENT_CODES)
def test_admin_consent_codes_require_admin_and_allow_single_app_fallback(code: str) -> None:
    description = f"{code}: Admin approval required for this resource. Trace ID: 1234"
    diagnosis = microsoft.diagnose("access_denied", description)

    assert isinstance(diagnosis, MicrosoftDiagnosis)
    assert diagnosis.kind == "admin_consent"
    assert diagnosis.code == code
    assert diagnosis.summary.startswith("Not connected:")
    assert diagnosis.needs_admin_consent is True
    assert diagnosis.single_app_fallback is True
    assert microsoft.needs_admin("access_denied", description) is True


@pytest.mark.parametrize("code", WORK_VS_PERSONAL_CODES)
def test_work_vs_personal_codes_give_account_type_guidance(code: str) -> None:
    description = f"{code}: User account from identity provider does not exist in tenant."
    diagnosis = microsoft.diagnose("invalid_grant", description)

    assert diagnosis is not None
    assert diagnosis.kind == "work_vs_personal"
    assert diagnosis.code == code
    assert diagnosis.summary.startswith("Not connected:")
    assert diagnosis.needs_admin_consent is False
    assert diagnosis.single_app_fallback is False
    assert microsoft.needs_admin("invalid_grant", description) is False


@pytest.mark.parametrize("code", CONDITIONAL_ACCESS_CODES)
def test_conditional_access_codes_explain_policy_or_mfa_requirement(code: str) -> None:
    description = f"{code}: Access has been blocked by Conditional Access policies."
    diagnosis = microsoft.diagnose("interaction_required", description)

    assert diagnosis is not None
    assert diagnosis.kind == "conditional_access"
    assert diagnosis.code == code
    assert diagnosis.summary.startswith("Not connected:")
    assert diagnosis.needs_admin_consent is False
    assert diagnosis.single_app_fallback is False
    assert microsoft.needs_admin("interaction_required", description) is False


@pytest.mark.parametrize("code", ACCOUNT_BLOCKED_CODES)
def test_account_blocked_codes_explain_lockout_or_expired_session(code: str) -> None:
    description = f"{code}: Account is blocked or credential expired."
    diagnosis = microsoft.diagnose("invalid_grant", description)

    assert diagnosis is not None
    assert diagnosis.kind == "account_blocked"
    assert diagnosis.code == code
    assert diagnosis.summary.startswith("Not connected:")
    assert diagnosis.needs_admin_consent is False
    assert diagnosis.single_app_fallback is False
    assert microsoft.needs_admin("invalid_grant", description) is False


def test_error_strings_and_extraction_edge_cases() -> None:
    consent_only = classify("consent_required", "")
    assert consent_only is not None
    assert consent_only.kind == "admin_consent"
    assert consent_only.code == "consent_required"
    assert consent_only.needs_admin_consent is True
    assert consent_only.single_app_fallback is True
    assert microsoft.needs_admin("consent_required", "") is True

    interaction_only = classify("interaction_required", "Additional verification needed.")
    assert interaction_only is not None
    assert interaction_only.kind == "conditional_access"
    assert interaction_only.code == "interaction_required"
    assert interaction_only.needs_admin_consent is False

    lowercase = classify("access_denied", "Error aadsts900941 occurred during consent.")
    assert lowercase is not None
    assert lowercase.code == "AADSTS900941"
    assert lowercase.kind == "admin_consent"

    assert classify("access_denied", "") is None
    assert microsoft.needs_admin("access_denied", "") is False
    assert classify("server_error", "AADSTS999999: unknown code") is None
    assert microsoft.needs_admin("server_error", "AADSTS999999: unknown code") is False


def test_single_app_scopes_are_minimal_subsets_with_base_scopes() -> None:
    assert set(microsoft.SINGLE_APP_SCOPES) == {"mail", "calendar", "files", "teams"}
    admin_heavy = {
        "Sites.Read.All",
        "ChannelMessage.Read.All",
        "OnlineMeetingTranscript.Read.All",
    }
    expected_products = {
        "mail": ["Outlook"],
        "calendar": ["Calendar"],
        "files": ["OneDrive"],
        "teams": ["Teams"],
    }
    full = set(microsoft.MICROSOFT_SCOPES)
    for name, scopes in microsoft.SINGLE_APP_SCOPES.items():
        scope_set = set(scopes)
        assert {"User.Read", "offline_access"} <= scope_set
        assert scope_set < full
        assert scope_set.isdisjoint(admin_heavy)
        assert microsoft.products(scopes) == expected_products[name]


def test_admin_consent_url_supports_default_and_single_app_scope_set() -> None:
    default_url = microsoft.admin_consent_url("cid", "https://atlas.test/cb", "st-1")
    default_query = dict(parse_qsl(urlsplit(default_url).query))
    assert default_query["scope"] == "https://graph.microsoft.com/.default"

    mail_url = microsoft.admin_consent_url("cid", "https://atlas.test/cb", "st-2", scope_set="mail")
    mail_query = dict(parse_qsl(urlsplit(mail_url).query))
    assert mail_query["scope"] == " ".join(microsoft.SINGLE_APP_SCOPES["mail"])
