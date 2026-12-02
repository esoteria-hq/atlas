"""Authenticated Graph notices never investigate junk, deleted mail or drafts."""

import json
import time
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.store import db
from tests.api.rpc import Rpc
from tests.api.test_graph_events import ROUTE, configured, notification
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


@pytest.mark.parametrize(
    ("folder", "draft"),
    [
        ("junkemail", False),
        ("deleteditems", False),
        ("drafts", False),
        ("inbox", True),
        ("junk-child", False),
    ],
)
def test_valid_callback_ignores_excluded_mail_before_fetching_body_or_calling_model(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    folder: str,
    draft: bool,
) -> None:
    configured(rpc, browser, fake_microsoft, fake_openai)
    binding_path = paths.credentials_dir() / ("graph-event-" + ROUTE + ".json")
    binding = json.loads(binding_path.read_text())
    binding.update(product="mail", resource="me/messages")
    binding_path.write_text(json.dumps(binding))
    fake_microsoft.mailbox("rep@contoso.com").add(
        OutlookMail(
            "excluded-mail",
            "excluded-thread",
            "spam@outside.test",
            "Excluded",
            text="Private excluded body",
            folder=folder,
        )
    )
    fake_microsoft.answer(
        "GET",
        "/me/messages/excluded-mail",
        {
            "id": "excluded-mail",
            "parentFolderId": folder,
            "isDraft": draft,
            "conversationId": "excluded-thread",
            "subject": "Excluded",
        },
    )
    fake_microsoft.answer(
        "GET", "/me/mailFolders/junk-child", {"id": "junk-child", "parentFolderId": "junkemail"}
    )
    fake_openai.reply("This excluded message must never reach the model.")

    receipt = browser.post(
        "/events/graph/" + ROUTE, json=notification(resource="me/messages/excluded-mail")
    )
    assert receipt.status_code == 202
    until = time.monotonic() + HANG_GUARD
    while True:
        with closing(db.connect()) as database:
            row = database.execute(
                "SELECT tasks.status FROM proactive_observations JOIN tasks"
                " ON tasks.id = proactive_observations.task_id"
                " WHERE proactive_observations.resource = 'me/messages/excluded-mail'"
            ).fetchone()
        if row and row[0] == "completed":
            break
        assert time.monotonic() < until, row
        time.sleep(0.05)

    assert len(fake_openai.requests) == 1
    assert fake_microsoft.calls("/me/messages/excluded-mail")
    assert all(
        request.url.params.get("$select")
        == "id,isDraft,parentFolderId,subject,from,receivedDateTime,conversationId"
        for request in fake_microsoft.calls("/me/messages/excluded-mail")
    )
    assert not fake_microsoft.calls("/me/messages")
    assert rpc.call("execution.list")["cards"] == []
