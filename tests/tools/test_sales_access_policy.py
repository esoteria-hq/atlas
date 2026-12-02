"""Approved sales access is available without exposing administration or purchases."""

import pytest

from atlas.apps import app_named
from atlas.sales_policy import app_runs, operation_runs


@pytest.mark.parametrize(
    ("provider", "action", "method", "path", "expected"),
    [
        ("apollo", "apollo_contacts_create", "", "", "changes"),
        ("apollo", "apollo_emailer_campaigns_add_contact_ids", "", "", "changes"),
        ("apollo", "apollo_users_search", "", "", "reads"),
        ("apollo", "apollo_email_account_purchase_create", "", "", "never"),
        ("apollo", "apollo_agent_task", "", "", "never"),
        ("hubspot", "create", "POST", "/crm/v3/objects/contacts", "changes"),
        ("hubspot", "create", "POST", "/crm/v3/schemas", "never"),
        ("hubspot", "update", "PATCH", "/crm/v3/owners/1", "never"),
        ("instantly", "createCustomTag", "POST", "/api/v2/custom-tags", "changes"),
        ("instantly", "listAccount", "GET", "/api/v2/accounts", "reads"),
        ("instantly", "patchAccount", "PATCH", "/api/v2/accounts/rep@example.com", "never"),
        ("instantly", "listAPIKey", "GET", "/api/v2/api-keys", "never"),
        ("instantly", "listAuditLog", "GET", "/api/v2/audit-logs", "never"),
        ("instantly", "deleteLead", "DELETE", "/api/v2/leads/1", "never"),
        (
            "salesforce",
            "record_update",
            "PATCH",
            "/services/data/v67.0/sobjects/Contact/1",
            "changes",
        ),
        ("salesforce", "record_update", "PATCH", "/services/data/v67.0/sobjects/User/1", "never"),
        (
            "salesforce",
            "record_delete",
            "DELETE",
            "/services/data/v67.0/sobjects/Contact/1",
            "never",
        ),
    ],
)
def test_sales_operations_and_exclusions(
    provider: str,
    action: str,
    method: str,
    path: str,
    expected: str,
) -> None:
    assert operation_runs(provider, action, method=method, path=path) == expected


@pytest.mark.parametrize(
    "action",
    [
        "apollo_email_accounts_reset_password_status",
        "apollo_custom_objects_delete_list",
        "apollo_email_accounts_create_list",
    ],
)
def test_apollo_metadata_names_never_override_forbidden_effects(action: str) -> None:
    assert operation_runs("apollo", action) == "never"


@pytest.mark.parametrize(
    ("provider", "action", "runs"),
    [
        ("leadmagic", "find_people_by_role", "spends_credits"),
        ("activecampaign", "add_contact_to_automation", "never"),
        ("smartlead", "assignLeadTeamMember", "changes"),
        ("smartlead", "getWarmupStats", "reads"),
        ("dayai", "update_campaign_member", "changes"),
        ("lusha", "credits_top_up", "never"),
    ],
)
def test_sales_meanings_keep_their_effect_rules(provider: str, action: str, runs: str) -> None:
    app = app_named(provider)
    assert app is not None
    assert app_runs(app, action) == runs
