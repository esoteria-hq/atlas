"""One missing connection is one card (.scratch/proactivity/spec.md): the card already asking the
user to connect an app is found, so no other work asks again."""

from contextlib import closing
from datetime import UTC, datetime

from atlas.store import stuck_cards
from atlas.store.db import connect
from tests.api.document_records import work

AT = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)


def card_asking(connector: str) -> str:
    task = work("chat", f"Waits on {connector}", AT)
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id) VALUES(?,NULL,?,?,'event','o')",
            (task.id, f"Connect {connector}", AT.timestamp()),
        )
        database.execute(
            "INSERT INTO stuck_cards(task_id,stuck_task_id,reason,fix,stuck_at,connector) "
            "VALUES(?,?,?,'connect',?,?)",
            (task.id, task.id, f"{connector} isn't connected.", AT.timestamp(), connector),
        )
        database.commit()
    return task.id


def test_the_card_asking_to_connect_an_app_is_the_only_one() -> None:
    asking = card_asking("github")
    with closing(connect()) as database:
        assert stuck_cards.asking_to_connect(database, "github", besides="other") == asking
        assert stuck_cards.asking_to_connect(database, "github", besides=asking) is None
        assert stuck_cards.asking_to_connect(database, "hubspot", besides="other") is None


def test_a_dismissed_connect_card_no_longer_counts() -> None:
    asking = card_asking("github")
    with closing(connect()) as database:
        database.execute("INSERT INTO execution_attention(task_id,declined) VALUES(?,1)", (asking,))
        database.commit()
        assert stuck_cards.asking_to_connect(database, "github", besides="other") is None
