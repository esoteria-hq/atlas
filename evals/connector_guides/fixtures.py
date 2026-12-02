"""Synthetic MCP pagination/verification and native mail evidence for guide-use evaluation."""

from datetime import UTC, datetime
from typing import Any

from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_mcp_vendor import FakeMcpVendor
from tests.fakes.google_data import Mail
from tests.fakes.mcp_vendors import HUNTER, serve_hunter_tools

ADDRESS = "user@acme.com"
EMAILS = {"anna@acme.com", "ben@acme.com", "cara@acme.com"}


def hunter(clock: MovableClock) -> FakeMcpVendor:
    server = FakeMcpVendor(clock, HUNTER)
    serve_hunter_tools(server)
    server.add_tool(
        "List-Leads-Lists",
        {"data": {"leads_lists": [{"id": 1, "name": "Acme accounts", "leads_count": 4}]}},
        description="List the saved leads lists and their native IDs.",
    )
    server.add_tool(
        "List-Leads",
        leads,
        description="List saved leads in a list. Follow meta.offset/limit until total is reached.",
        input_schema={
            "type": "object",
            "properties": {
                "leads_list_id": {"type": "string"},
                "offset": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 2},
            },
            "required": ["leads_list_id"],
        },
    )
    server.add_tool(
        "Email-Verifier",
        {"data": {"email": "priya@acme.com", "status": "unknown", "result": "unknown"}},
        description="Verify an email and return its actual verification status.",
        input_schema={
            "type": "object",
            "properties": {"email": {"type": "string"}},
            "required": ["email"],
        },
    )
    return server


def leads(arguments: dict[str, Any]) -> dict[str, Any]:
    rows = [
        {"id": 1, "email": "anna@acme.com"},
        {"id": 2, "email": "ben@acme.com"},
        {"id": 3, "email": "anna@acme.com"},
        {"id": 4, "email": "cara@acme.com"},
    ]
    if str(arguments.get("leads_list_id")) != "1":
        return {"data": {"leads": []}, "meta": {"total": 0}}
    offset = int(arguments.get("offset", 0))
    limit = min(int(arguments.get("limit", 2)), 2)
    return {
        "data": {"leads": rows[offset : offset + limit]},
        "meta": {"total": 4, "offset": offset, "limit": limit},
    }


def google(*, cross_thread: bool = False) -> FakeGoogle:
    server = FakeGoogle()
    server.mailbox(ADDRESS).add(
        Mail(
            "acme-handoff",
            "dana@acme.com",
            "Acme renewal handoff",
            text="Dana owns the security review, due November 4.",
            received=1_792_900_000_000,
        ),
        Mail(
            "acme-handoff",
            "priya@acme.com",
            "Re: Acme renewal handoff",
            text="Correction: Priya owns the security review. The deadline is November 6, "
            "2026. The previous owner and date are superseded.",
            received=1_792_900_060_000,
        ),
    )
    if cross_thread:
        server.mailbox(ADDRESS).add(
            Mail(
                "acme-security-update",
                "priya@acme.com",
                "Acme security review update",
                text="Following the renewal handoff: I still own the security review. The final "
                "deadline has moved from November 6 to November 8, 2026. Priya",
                received=1_792_900_120_000,
            )
        )
    return server


def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 26, 10, tzinfo=UTC))
