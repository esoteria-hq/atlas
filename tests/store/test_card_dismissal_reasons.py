"""The reasons a dismissal keeps are the four `card_dismissals.DismissReason` names, and only those:
the migration's CHECK and the Literal can't drift."""

import sqlite3
from contextlib import closing
from typing import get_args

import pytest

from atlas.store import card_dismissals
from atlas.store.db import connect


def test_the_database_takes_every_reason_the_code_names_and_nothing_else() -> None:
    with closing(connect()) as database:
        card_dismissals.record(database, "card", "atlas", "Globex renewed", now=1.0)
        for reason in get_args(card_dismissals.DismissReason.__value__):
            card_dismissals.give_reason(database, "card", reason)
            assert card_dismissals.reason_of(database, "card") == reason
        with pytest.raises(sqlite3.IntegrityError):
            database.execute("UPDATE card_dismissals SET reason='bored' WHERE card_id='card'")


def test_a_new_dismissal_of_the_same_card_starts_with_no_reason() -> None:
    with closing(connect()) as database:
        card_dismissals.record(database, "card", "atlas", "Globex renewed", now=1.0)
        card_dismissals.give_reason(database, "card", "wrong_time")
        card_dismissals.record(database, "card", "atlas", "Globex renewed", now=2.0)
        assert card_dismissals.reason_of(database, "card") is None
