"""Bundled domain/app skills and read-only connector tool calls place untagged chats in their
work area without overriding an area the user chose or tagging generic communication tools."""

from __future__ import annotations

from contextlib import closing

import pytest

from atlas.store import chat_areas, custom_mcp, db, sessions, work_area_rules
from atlas.work_areas import WorkArea


@pytest.mark.parametrize(
    ("skill", "expected"),
    [
        # Sales domain & app skills
        ("deal-management", "sales"),
        ("crm-work", "sales"),
        ("account-research", "sales"),
        ("draft-outreach", "sales"),
        ("using-pipedrive", "sales"),
        ("using-attio", "sales"),
        ("using-zoho-crm", "sales"),
        ("using-hosted-mcp-sales", "sales"),
        ("apollo-prospect", "sales"),
        ("fullenrich-full-org", "sales"),
        # Marketing domain & app skills
        ("ad-spend-watch", "marketing"),
        ("weekly-marketing-report", "marketing"),
        ("launch-plan", "marketing"),
        ("copy-review", "marketing"),
        ("activecampaign-campaign-strategist", "marketing"),
        ("mailgun-campaign-preflight", "marketing"),
        # Finance domain & app skills
        ("subscription-management", "finance"),
        ("answer-a-spend-question", "finance"),
        ("using-xero", "finance"),
        ("using-brex", "finance"),
        ("using-ramp", "finance"),
        ("using-zoho-books", "finance"),
        ("stripe-best-practices", "finance"),
        ("mercury-cash-reconciliation", "finance"),
        ("ramp-manage-bills", "finance"),
        # Operations domain & app skills
        ("contract-review", "operations"),
        ("task-management", "operations"),
        ("customer-service", "operations"),
        ("using-monday", "operations"),
        ("using-todoist", "operations"),
        ("using-zoho-desk", "operations"),
        ("using-hosted-mcp-productivity", "operations"),
        ("atlassian-triage-issue", "operations"),
        ("clickup-task-decomposition", "operations"),
        ("notion-tasks-build", "operations"),
        ("glean-catch-up", "operations"),
        # Make domain & design app skills
        ("docx", "make"),
        ("pptx", "make"),
        ("xlsx", "make"),
        ("canvas", "make"),
        ("deck-brand-kit", "make"),
        ("using-figma", "make"),
        ("using-canva", "make"),
        ("using-hosted-mcp-design", "make"),
        ("figma-design-to-code", "make"),
        ("canva-brand-check", "make"),
        # Communication / generic skills must stay None
        ("using-google", None),
        ("using-slack", None),
        ("using-hosted-mcp-communications", None),
        ("twilio-send-message", None),
        ("agentmail-check-email", None),
        ("writing-routines", None),
        ("about-atlas", None),
    ],
)
def test_skill_loaded_places_chat_by_domain_or_provider(
    skill: str, expected: WorkArea | None
) -> None:
    sid = f"skill-chat-{skill}"
    with closing(db.connect()) as database:
        sessions.create_session(database, sid, source="chat", model="gpt-5", now=1.0)
        work_area_rules.skill_loaded(database, sid, skill)
        assert chat_areas.area_of(database, sid) == expected


def test_read_tool_places_untagged_chat_for_domain_apps_and_hosted_mcp() -> None:
    with closing(db.connect()) as database:
        buffer_conn = custom_mcp.save(
            database,
            name="Buffer",
            url="https://mcp.buffer.com/mcp",
            auth="oauth",
            tools=[],
            now=1.0,
            preset_id="buffer",
        )
        cases: list[tuple[str, str, dict[str, object], WorkArea | None]] = [
            ("t-hubspot", "RunAppAction", {"app": "hubspot", "action": "deals_list"}, "sales"),
            ("t-qb", "RunAppAction", {"app": "quickbooks", "action": "invoices_list"}, "finance"),
            (
                "t-buffer",
                "RunAppAction",
                {"connection": buffer_conn.id, "action": "list"},
                "marketing",
            ),
            ("t-notion", "SearchNotion", {"query": "Q4 notes"}, "operations"),
            ("t-gmail", "SearchEmails", {"query": "invoice"}, None),
            ("t-slack", "RunAppAction", {"app": "slack", "action": "search"}, None),
        ]
        for sid, tool_name, args, expected in cases:
            sessions.create_session(database, sid, source="chat", model="gpt-5", now=1.0)
            work_area_rules.tool_used(database, sid, tool_name, args)
            assert chat_areas.area_of(database, sid) == expected, (sid, tool_name)


def test_read_tool_never_overrides_user_chosen_area() -> None:
    with closing(db.connect()) as database:
        sessions.create_session(database, "user-sales", source="chat", model="gpt-5", now=1.0)
        chat_areas.started_from(database, "user-sales", area="sales", starter=None)
        work_area_rules.tool_used(
            database, "user-sales", "RunAppAction", {"app": "quickbooks", "action": "invoices_list"}
        )
        assert chat_areas.area_of(database, "user-sales") == "sales"
