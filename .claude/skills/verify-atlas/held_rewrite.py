"""A change said to a waiting email whose rewrite waits, for `productivity-engine.py`
(features/approvals.md, A yes said while Atlas rewrites): after `rewrite-held`, the next card words
read as the change `make it shorter`, and Atlas's rewrite of that email waits until
`release-rewrite`, so the user can speak to the card while it changes. The reading and the rewrite
are scripted; what the app and the engine do with them is not."""

import json
from contextlib import closing
from typing import Any, Protocol

from atlas.approvals import revising
from atlas.store import approvals
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.side_calls import is_app_act_call, is_revise_call, revised_draft

SHORTER = "Hi Priya, Thursday works. Maya"


class Scripted(Protocol):
    model: FakeOpenAI


HELD: list[Hold] = []


def hold(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """`{"card_id": …}` (needed when several emails wait; optional `body`)."""
    with closing(connect()) as database:
        waiting = [
            card
            for card in approvals.waiting_cards(database)
            if card.kind == "email.send"
            and (not given.get("card_id") or card.id == given["card_id"])
        ]
    if len(waiting) != 1:
        raise ValueError("Choose exactly one waiting email to rewrite.")
    fields = {**revising.revisable(waiting[0]), "body": str(given.get("body", SHORTER))}
    reading = {
        "verb": "revise",
        "phrase_ids": [],
        "words": "make it shorter",
        "amount": None,
        "currency": None,
        "book": None,
    }
    fixture.model.reply(json.dumps(reading), when=is_app_act_call)
    held = Hold()
    HELD.append(held)
    fixture.model.reply(held, json.dumps(revised_draft(fields)), when=is_revise_call)
    return {"card_id": waiting[0].id, "holding": "its next rewrite"}


def release(_fixture: object) -> dict[str, object]:
    if not HELD:
        raise ValueError("No rewrite is held.")
    held = HELD.pop()
    reached = held.reached()
    held.release()
    return {"released": "the rewrite", "it_had_reached_the_hold": reached}
