"""Source health says Interrupted once what it last proved has lapsed: a Gmail watch past its
expiry. A quiet Slack is not interrupted: nothing checks it, it tells Atlas of a message."""

import json
from contextlib import closing

from atlas.api.source_handlers import describe
from atlas.integrations import google_event_bindings as bindings
from atlas.store import db, source_positions
from atlas.store.connections import save_connection

ROUTE = "b" * 32


def test_a_gmail_watch_past_its_expiry_reads_interrupted() -> None:
    with closing(db.connect()) as database:
        account = save_connection(
            database,
            provider="google",
            address="rep@acme.com",
            name="Rep",
            scopes=("https://www.googleapis.com/auth/gmail.modify",),
            now=0,
        )
        bindings.save(
            ROUTE,
            bindings.Binding(
                account.id,
                "gmail",
                ("INBOX",),
                1,
                callback_url="https://atlas.example.com/events/google/" + ROUTE,
                topic="projects/atlas/topics/mail",
                service_account="push@atlas.iam.gserviceaccount.com",
            ),
        )
        source_positions.save(
            database,
            account.id,
            "google-watch:" + ROUTE,
            json.dumps({"historyId": "7", "expiration": str(2_000_000), "binding_revision": 1}),
            None,
            1_000,
            again_at=1_500,
        )

        def gmail(now: float) -> tuple[str, str]:
            health = next(
                h for h in describe(database, None, now).connections if h.product == "Gmail"
            )
            return health.state, health.reason

        assert gmail(1_500)[0] == "monitoring"
        state, reason = gmail(2_001)
        assert state == "interrupted"
        assert reason.startswith("Gmail stopped telling Atlas about new mail.")
