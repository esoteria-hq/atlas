"""A complete supplied CSV is observed source data, independent of CRM or paid lookup."""

from contextlib import closing

import pytest

from atlas.store import saved_results
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.tool_runs import tool_output
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


@pytest.mark.parametrize("partial", [False, True])
def test_import_only_complete_observed_csv_without_a_connected_provider(
    partial: bool,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    saved = saved_results.save(
        session_id,
        "Supplied buyers",
        "Name,Company,Email\nPriya Shah,Acme,priya@acme.com\nAnna Weber,Werk,anna@werk.de",
        now=clock().timestamp(),
    )
    fake_openai.reply(
        ToolCall(
            "Read",
            {"path": "saved/" + saved.name + ".txt", "limit": 2 if partial else 10},
            call_id="file",
        )
    )
    fake_openai.reply(
        ToolCall(
            "SaveAppProspects",
            {
                "name": "Supplied buyers",
                "from_call": "file",
                "format": "csv",
                "field_paths": {"name": "Name", "company": "Company", "email": "Email"},
            },
            call_id="import",
        )
    )
    fake_openai.reply("Used the observed supplied list without a paid search.")
    rpc.submit(
        session_id, "Use this supplied CSV for draft preparation; do not find or send anything."
    )
    imported = tool_output(fake_openai, "import")
    if partial:
        assert "complete" in imported["error"]
        return
    assert imported["kept"] == 2
    assert imported["source"] == "supplied-file"
    with closing(connect()) as database:
        from atlas.store.prospects import list_rows

        rows = list_rows(database, imported["list_id"], limit=10).rows
        assert [row.prospect.email for row in rows] == ["priya@acme.com", "anna@werk.de"]
        assert all(row.prospect.email_status == "" for row in rows)
