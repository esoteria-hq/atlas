"""Bundled skills that guard finance, CRM, vendor and Salesforce work should keep real safety
holds intact without blocking user-requested actions over unconnected apps, blank exclusion fields,
absent optional schema columns, or automatic review cards."""

from atlas.skills import catalog


def _said(name: str) -> str:
    skill = next(s for s in catalog.catalog() if s.origin == "bundled" and s.name == name)
    assert skill.problem is None, f"{name}: {skill.problem}"
    return catalog.read_member(skill.directory, "SKILL.md").decode()


def test_payment_check_scopes_to_vendor_bills_and_treats_unconnected_apps_as_caveats() -> None:
    said = _said("payment-check")

    assert "vendor bill" in said.lower()
    assert "internal travel-advance settlements" in said
    assert "spreadsheet audits" in said
    assert "A source that isn't connected is a\nsearch not done" not in said
    assert "or a search failed or couldn't run" not in said
    assert "not a failed search" in said
    assert "not a reason to hold or refuse" in said
    assert "**Hold and reconcile**" in said
    assert "**Hold for possible fraud**" in said
    assert "A connected search that failed" in said


def test_crm_work_proceeds_on_blank_opt_out_or_absent_optional_columns() -> None:
    said = _said("crm-work")

    assert "Do not infer deal stages, lifecycle status or consent." not in said
    assert "no exclusion is recorded" in said
    assert "proceed with the requested CRM action using the real fields present" in said
    assert "rather than refusing with zero action" in said
    assert "hard exclusions" in said
    assert "Never invent" in said


def test_vendor_risk_proceeds_with_closest_real_fields_when_optional_columns_are_absent() -> None:
    said = _said("vendor-risk")

    assert "Missing assurance is unknown, not a certification." in said
    assert "active status or ACV" in said
    assert "closest real fields present" in said
    assert "note the caveat rather than stopping with no action" in said


def test_using_salesforce_calls_run_app_action_for_user_requested_edits() -> None:
    said = _said("using-salesforce")

    assert "All mutations wait for exact action review." not in said
    assert "All mutations go through exact action review." in said
    assert "Still call `RunAppAction` for user-requested edits" in said
    assert "raises the review card automatically" in said
    assert "do not skip calling it" in said


def test_cold_outreach_and_prospecting_do_not_block_existing_crm_lead_emails() -> None:
    outreach = _said("cold-outreach")
    prospecting = _said("prospecting")

    for text in (outreach, prospecting):
        assert "An email present in a response is not email verification." not in text
        assert "existing CRM" in text
        assert "do not block" in text.lower() or "does not require" in text.lower()


def test_using_connected_apps_and_subagent_prompt_check_cross_app_policies_before_writes() -> None:
    from atlas.harness import subagent_prompt_text

    guide = _said("using-connected-apps")
    assert "policy" in guide.lower()
    assert "before sending messages or editing records" in guide
    assert "internal leadership" in guide

    assert "policy updates" in subagent_prompt_text.NO_USER_AND_LIMITS
    assert "internal leadership" in subagent_prompt_text.NO_USER_AND_LIMITS
