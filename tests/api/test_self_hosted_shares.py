"""A self-hosted Atlas makes no share links and serves no share page: no gateway proves who opens
one, so the viewer header a request carries is nobody's word."""

from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.bearer import VIEWER_HEADER
from atlas.sign_in_return import SHARE_PREFIX
from atlas.store import db, file_shares
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI

NOTES: dict[str, Any] = {"name": "Acme notes.docx", "blocks": [{"text": "Acme renews at 48,000."}]}
UNREACHABLE = "Links need Atlas to be reachable from the internet."


def test_behind_a_proxy_a_self_hosted_atlas_still_offers_the_file_itself(
    fake_openai: FakeOpenAI, hosted_rpc: Rpc
) -> None:
    file_id = run_tool(fake_openai, hosted_rpc, "WriteDocument", NOTES).result["file"]["id"]

    for how in ({"expires_in_days": 7}, {"people": ["dana@acme.com"]}):
        with pytest.raises(RpcError) as refused:
            hosted_rpc.call("share.create", {"file_id": file_id, **how})
        assert refused.value.message == UNREACHABLE
    assert hosted_rpc.call("share.list", {"file_id": file_id}) == {
        "shares": [],
        "reachable": False,
    }


def test_a_share_kept_on_a_self_hosted_profile_never_opens_for_a_named_viewer(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient
) -> None:
    file_id = run_tool(fake_openai, rpc, "WriteDocument", NOTES).result["file"]["id"]
    with closing(db.connect()) as database:
        share = file_shares.make(
            database,
            config.profile_name(),
            file_shares.target_of(database, file_id),
            people=["dana@acme.com"],
            expires_in_days=None,
            now=0,
        )
        database.commit()

    opened = browser.get(SHARE_PREFIX + share.token, headers={VIEWER_HEADER: "dana@acme.com"})

    assert opened.status_code == 404
    assert "Acme renews" not in opened.text


def test_atlas_offers_the_file_itself_where_nobody_else_can_reach_atlas(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    file_id = run_tool(fake_openai, rpc, "WriteDocument", NOTES).result["file"]["id"]

    asked = run_tool(
        fake_openai,
        rpc,
        "ShareFile",
        {"file_id": file_id, "file_name": "Acme notes.docx", "people": ["dana@acme.com"]},
    ).result

    assert "Links aren't available on this Atlas" in asked["error"]
    assert "DraftExternalMessage" in asked["error"] and "download" in asked["error"]
    assert rpc.call("approval.list")["cards"] == []
    assert rpc.call("share.list", {"file_id": file_id})["shares"] == []
