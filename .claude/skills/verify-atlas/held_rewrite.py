"""A change said to a waiting email whose rewrite waits, for `productivity-engine.py`
(features/approvals.md, A yes said while Atlas rewrites): after `rewrite-held`, the next card words
read as the change `make it shorter`, and Atlas's rewrite of that email waits until
`release-rewrite`, so the user can speak to the card while it changes. The reading and the rewrite
are scripted; what the app and the engine do with them is not."""

import json
import sqlite3
from contextlib import closing
from typing import Any, Protocol

from atlas.approvals import revising
from atlas.store import approvals
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.side_calls import is_app_act_call, is_revise_call, revised_draft

SHORTER = "Hi Priya, Thursday works. Maya"


class Rewrite(Protocol):
    """What these scenarios use of the engine fixture."""

    model: FakeOpenAI
    rewrite_hold: Hold | None


def the_waiting_email(database: sqlite3.Connection, given: dict[str, Any]) -> approvals.Card:
    """The one waiting email, or the one `given["card_id"]` names when several wait."""
    waiting = [
        card
        for card in approvals.waiting_cards(database)
        if card.kind == "email.send" and (not given.get("card_id") or card.id == given["card_id"])
    ]
    if len(waiting) != 1:
        raise ValueError("Choose exactly one waiting email.")
    return waiting[0]


def hold(fixture: Rewrite, given: dict[str, Any]) -> dict[str, object]:
    with closing(connect()) as database:
        card = the_waiting_email(database, given)
    fields = {**revising.revisable(card), "body": SHORTER}
    reading = {
        "verb": "revise",
        "phrase_ids": [],
        "words": "make it shorter",
        "amount": None,
        "currency": None,
        "book": None,
    }
    fixture.model.reply(json.dumps(reading), when=is_app_act_call)
    fixture.rewrite_hold = Hold()
    fixture.model.reply(
        fixture.rewrite_hold, json.dumps(revised_draft(fields)), when=is_revise_call
    )
    return {"card_id": card.id, "holding": "its next rewrite"}


def release(fixture: Rewrite) -> dict[str, object]:
    if fixture.rewrite_hold is None:
        raise ValueError("No rewrite is held.")
    reached = fixture.rewrite_hold.reached()
    fixture.rewrite_hold.release()
    fixture.rewrite_hold = None
    return {"released": "the rewrite", "it_had_reached_the_hold": reached}
