"""A brief reads retained sales evidence whatever its skill names: its run has a routine run's
tools."""

import base64

import pytest

from atlas import config
from tests.api.rpc import Rpc
from tests.api.test_briefs import wait_documents
from tests.api.test_campaign_checks import campaign_mailbox as campaign_mailbox
from tests.api.test_campaign_checks import request_send
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


@pytest.mark.parametrize("personal", [False, True])
def test_morning_brief_reads_retained_sales_outcomes_whatever_its_skill_names(
    personal: bool,
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    campaign_id, person_id = campaign_mailbox
    request_send(
        rpc,
        fake_openai,
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    if personal:
        content = (
            "---\nname: morning-brief\ndescription: CRM only\nsources: [crm]\n---\nShow only deals."
        )
        rpc.call(
            "skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}}
        )
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply(
        ToolCall("SearchCampaignOutcomes", {"query": "Founder sequence"}, call_id="evidence")
    )
    fake_openai.reply("# Morning brief\nReview the founder sequence's actual outcomes.")
    rpc.call("brief.generate", {"kind": "morning"})
    assert wait_documents(rpc, 1)[0]["kind"] == "morning"
    evidence = tool_output(fake_openai, "evidence")
    # A personal copy's `sources` says what to read, not which tools the run gets: a brief's run
    # has a routine run's tools (docs/adr/2026-11-04-built-in-briefs-get-a-routines-tools.md).
    assert evidence.get("campaigns"), evidence
    assert evidence["campaigns"][0]["name"] == "Founder sequence"
    assert evidence["campaigns"][0]["progress"]["sent"] == 1
    assert evidence["campaigns"][0]["progress"]["delivered"] == 0
    assert "id" not in evidence["campaigns"][0]
    assert len(fake_google.sent("rep@acme.com")) == 1
