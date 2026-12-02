"""Where a word of Atlas's own work about an Open item goes is one answer (`one_card.where`): for
every state the item's card can be in, and whether this work's own card waits on the user, the
move a refused card names is the move the engine takes, so a model following each refusal is
never sent back (live run 2026-11-14-23-51-44-89437 was, four times)."""

from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.store import one_card, open_items
from atlas.store.db import connect
from tests.api.document_records import work

AT = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)
NOW = AT.timestamp()

# The item's other card: how it stands (visible, shown, set aside until), whose work it is, its
# work's status and wait, whether it says something and whether the user is discussing it.
STATES: dict[str, tuple[int, bool, float | None, str, str, str | None, bool, bool]] = {
    "a result": (1, True, None, "event", "completed", None, True, False),
    "waiting on the user": (1, True, None, "event", "waiting", "answer", False, False),
    "waiting on the user, who is on it": (1, True, None, "event", "waiting", "answer", False, True),
    "at work": (1, True, None, "event", "running", None, True, False),
    "set aside": (1, True, NOW + 86400, "event", "completed", None, True, False),
    "still to come": (0, False, None, "event", "completed", None, True, False),
    "the user's own": (1, True, None, "rep", "completed", None, True, False),
}

# What the work's word becomes, by the other card's state, when its own card waits on no one.
EXPECTED: dict[str | None, type[one_card.Answer]] = {
    None: one_card.OwnCard,
    "a result": one_card.Join,
    "waiting on the user": one_card.Withdraw,
    "waiting on the user, who is on it": one_card.Join,
    "at work": one_card.Join,
    "set aside": one_card.Record,
    "still to come": one_card.Record,
    "the user's own": one_card.Record,
}


def an_item() -> str:
    with closing(connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": "dana-order-form",
                "text": "Dana's signed order form",
                "done_when": "The signed form went to Dana",
                "waiting_on": "user",
                "check_at": None,
            },
            evidence="Dana's email.",
            task_id="",
            now=NOW,
        )
        database.commit()
    return item.id


def a_card(
    item: str | None,
    *,
    visible: int = 1,
    shown: bool = True,
    until: float | None = None,
    origin: str = "event",
    status: str = "running",
    wait: str | None = None,
    says: bool = False,
    discussed: bool = False,
) -> str:
    task = work("chat", "Atlas at work", AT)
    discussion = work("chat", "The user's discussion of it", AT).session_id if discussed else None
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,shown_at,open_item_id,communication,discussion_session_id) "
            "VALUES(?,NULL,'Dana',?,?,'o',?,?,?,?,?)",
            (
                task.id,
                NOW,
                origin,
                visible,
                NOW if shown else None,
                item,
                "Dana wants the signed form." if says else None,
                discussion,
            ),
        )
        database.execute(
            "INSERT INTO execution_attention(task_id,until_at) VALUES(?,?)", (task.id, until)
        )
        database.execute(
            "UPDATE tasks SET status=?,wait_reason=? WHERE id=?", (status, wait, task.id)
        )
        database.commit()
    return task.id


@pytest.mark.parametrize("own_waits", [False, True])
@pytest.mark.parametrize("state", [None, *STATES])
def test_a_refused_word_names_the_move_the_engine_takes(state: str | None, own_waits: bool) -> None:
    item = an_item()
    other = None
    if state is not None:
        visible, shown, until, origin, status, wait, says, discussed = STATES[state]
        other = a_card(
            item,
            visible=visible,
            shown=shown,
            until=until,
            origin=origin,
            status=status,
            wait=wait,
            says=says,
            discussed=discussed,
        )
    own = a_card(
        None, status="waiting" if own_waits else "running", wait="answer" if own_waits else None
    )

    with closing(connect()) as database:
        answer = one_card.where(database, own, item, now=NOW)
        joined = one_card.join_refusal(database, own, item, other, now=NOW) if other else None

    assert isinstance(answer, one_card.OwnCard if own_waits else EXPECTED[state])
    refused = one_card.refusal(answer)
    match answer:
        case one_card.OwnCard():
            assert refused is None
            assert other is None or (joined is not None and "without join_card" in joined)
        case one_card.Join(card=card, worked_on=how):
            assert card == other and joined is None
            assert refused is not None and f"join_card {other}" in refused
            assert (how is not None) == (state == "waiting on the user, who is on it")
        case one_card.Withdraw(card=card):
            assert card == other and joined == refused
            assert refused is not None and f"card {other}" in refused
            assert "withdraw_card" in refused and "publish your own card" in refused
        case one_card.Record():
            assert refused is not None and "Record the news on the item" in refused
            assert joined is not None and joined.endswith(refused)
