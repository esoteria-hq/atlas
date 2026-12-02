"""Passed-over records keep 90 days and go with Forget everything."""

from contextlib import closing

from atlas.store import passed_over
from atlas.store.connections import save_connection
from atlas.store.db import connect

DAY = 86400.0


def _passed(connection_id: str, item_id: str) -> passed_over.PassedOver:
    return passed_over.PassedOver(
        connection_id, "google", "mail", item_id, 0.0, "promotion", author="offers@shop.example"
    )


def test_records_past_their_90_days_go_and_forget_everything_takes_the_rest() -> None:
    with closing(connect()) as database:
        account = save_connection(
            database, provider="google", address="rep@acme.com", name="Rep", scopes=(), now=0.0
        ).id
        passed_over.record(database, [_passed(account, "old")], now=0.0)
        passed_over.record(database, [_passed(account, "new")], now=80 * DAY)

        passed_over.prune(database, now=91 * DAY)

        kept = passed_over.matching(database, author="offers@shop")
        assert [record.item.item_id for record in kept] == ["new"]
        passed_over.forget_all(database)
        assert passed_over.matching(database, author="offers@shop") == []
