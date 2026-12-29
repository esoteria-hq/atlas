"""Microsoft Entra AADSTS error classifier and minimal single-app scope fallback."""

from atlas.integrations import microsoft
from atlas.integrations.microsoft_errors import classify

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
