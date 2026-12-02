"""A changed effective outreach workflow invalidates unsent preparation while preserving sources."""

import base64

from tests.api.rpc import Rpc
from tests.api.test_campaign_checks import campaign_mailbox as campaign_mailbox
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI


def test_effective_skill_change_requires_refresh_and_reopens_only_affected_work(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    campaign_id, person_id = campaign_mailbox
    content = (
        "---\nname: cold-outreach\ndescription: Brief personal "
        "outreach\n---\nUse a short warm opener."
    )
    rpc.call("skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}})
    stale = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignPerson",
        {
            "action": "draft",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "subject": "Hello",
            "body": "Old style",
        },
    )
    assert "workflow" in stale.result.get("error", "").lower(), stale.result
    revised = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "changes": {"tone": ""},
        },
    )
    assert revised.result["campaign"]["revision"] == 2
    current = run_tool(fake_openai, rpc, "ReadCampaign", {"campaign_id": campaign_id})
    assert current.result["people"][0]["requirements"]["draft"]["status"] == "pending"
    prepared = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignPerson",
        {
            "action": "draft",
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "person_id": person_id,
            "subject": "Hello",
            "body": "Hi Priya, could a call help?",
        },
    )
    assert prepared.result["saved"] is True
