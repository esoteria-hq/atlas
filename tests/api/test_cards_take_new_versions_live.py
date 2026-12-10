"""A waiting card's new version reaches the window live, and the user's unsent edits travel with
a change in words, over /ws."""

import json
from contextlib import closing
from typing import Any

import pytest

from atlas.harness.draft_revising import INSTRUCTIONS
from atlas.store import approvals, db
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_approval_revise import (
    TO_PRIYA,
    a_card,
    next_update,
    stored,
)
from tests.api.test_ws_approval_revise import place as place
from tests.fakes.fake_openai import FakeOpenAI, conversation, prompt_sent
from tests.fakes.side_calls import revised_draft

type Json = dict[str, Any]

EDITED = "Hi Priya,\n\nThanks for the call. Thursday at 3 works better for the review.\n\nRowan"
SHORTER = "Hi Priya,\n\nThursday at 3 works.\n\nRowan"


def _routed(body: Json) -> bool:
    return prompt_sent(body) == INSTRUCTIONS


def test_make_it_shorter_rewrites_the_users_unsent_edits_not_the_stored_draft(
    rpc: Rpc,
    place: tuple[str, str],
    fake_openai: FakeOpenAI,
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    fake_openai.reply(revised_draft({"subject": "Pilot", "body": SHORTER}), when=_routed)

    card = rpc.call(
        "approval.revise",
        {
            "approval_id": email,
            "words": "make it shorter",
            "expected_revision": 1,
            "edits": {"subject": "Pilot", "body": EDITED, "cc": ["raj@acme.com"]},
        },
    )["card"]

    asked = json.loads(conversation(fake_openai.side_requests[-1])[-1]["content"])
    assert asked["draft"] == {"subject": "Pilot", "body": EDITED}
    assert (card["status"], card["body"]["email"]["body"], card["body"]["email"]["subject"]) == (
        "pending",
        SHORTER,
        "Pilot",
    )
    assert card["body"]["email"]["cc"] == ["raj@acme.com"]
    assert next_update(rpc)["content_revision"] == card["content_revision"]

    undone = rpc.call(
        "approval.revise_undo",
        {"approval_id": email, "expected_revision": card["content_revision"]},
    )["card"]

    assert (undone["body"]["email"]["body"], undone["body"]["email"]["cc"]) == (
        EDITED,
        ["raj@acme.com"],
    )
    assert stored(email).proposed_payload == TO_PRIYA


def test_a_stale_send_is_refused_and_the_window_hears_the_new_version(
    rpc: Rpc,
    place: tuple[str, str],
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    with closing(db.connect()) as database:
        changed = approvals.revise(
            database, email, {**TO_PRIYA, "body": "Updated in another window."}, expected_revision=1
        )
    assert changed is not None

    with pytest.raises(RpcError, match="Review the updated version"):
        rpc.call(
            "approval.decide",
            {"approval_id": email, "decision": "approve", "expected_revision": 1},
        )

    shown = next_update(rpc)
    assert (shown["status"], shown["content_revision"]) == ("pending", changed.content_revision)
    assert shown["body"]["email"]["body"] == "Updated in another window."
    assert stored(email).status == "pending"
