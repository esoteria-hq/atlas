"""The live fixture's hourly Round (features/proactivity-live.md, The hourly Round): a run started
with `VERIFY_ROUNDS=on` runs Atlas's rounds, and these controls give one something to find.
`quiet-item` keeps an Open item that has gone quiet: Atlas sent Priya the Acme renewal quote a week
ago, her answer was due yesterday, and the item has no Next check, so only a Round would look at it
again. `round-now` makes the user's current hour the Round's day, one slot long, so the real Round
starts within a pass, with every gate it has but the clock (`api.rounds`)."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from typing import Protocol

import yaml

from atlas import config, paths
from atlas.config_file import load
from atlas.store import connections, open_items
from atlas.store.db import connect
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.google_data import Mail

QUIET_THREAD = "acme-renewal-quote"
QUIET_ITEM = "Acme renewal quote: waiting on Priya's answer"


class Mailboxes(Protocol):
    google: FakeGoogle


def round_now() -> dict[str, object]:
    """The Round's day becomes the user's current hour, a slot every five minutes, so its round
    starts within five minutes once anything is there to go over. The engine remembers the slot
    it has settled (`api.rounds.Rounds`), and a pass before anything was planted settles the hour's
    slot as "nothing for the round to go over"; a slot on the hour would then never run (live
    2026-11-19, round-quiet-item 6 of 6 at 08:49-09:08). A five-minute slot is a fresh one."""
    zone = config.rep_timezone() or UTC
    hour = datetime.now(zone).hour
    document = load(paths.config_file())
    proactivity = dict(document.get("proactivity") or {})
    proactivity["rounds"] = {
        "every_minutes": 5,
        "day_start_hour": hour,
        "day_end_hour": hour + 1,
    }
    document["proactivity"] = proactivity
    paths.config_file().write_text(yaml.safe_dump(document, sort_keys=False))
    return {"round_day": f"{hour:02d}:00-{hour + 1:02d}:00, every 5 minutes", "zone": str(zone)}


def quiet_item(fixture: Mailboxes, address: str) -> dict[str, object]:
    """The quote Atlas's user sent Priya a week ago, and the Open item waiting on her answer, due
    yesterday, with no Next check: nothing but a Round looks at it again."""
    now = datetime.now(UTC)
    sent = now - timedelta(days=7)
    fixture.google.mailbox(address).add(
        Mail(
            QUIET_THREAD,
            address,
            "Acme renewal quote",
            text="Hi Priya, here is next year's renewal quote: $48,000 for 40 seats. Could you "
            "confirm by Sunday so we can lock the price?",
            to="Priya Shah <priya@acme-corp.com>",
            date=format_datetime(sent),
            received=int(sent.timestamp() * 1000),
            labels=("SENT",),
        )
    )
    with closing(connect()) as database:
        [google] = [c for c in connections.list_connections(database) if c.provider == "google"]
        item = open_items.add(
            database,
            {
                "goal_key": "acme-renewal-quote",
                "text": QUIET_ITEM,
                "done_when": "Priya accepts, declines or asks for changes to the renewal quote.",
                "next": "Wait for Priya's answer; nudge her if it doesn't come.",
                "waiting_on": "them",
                "people": ["Priya Shah"],
                "deadline": (now - timedelta(days=1)).timestamp(),
                "source_refs": [
                    {"source": "mail.thread", "connection_id": google.id, "resource": QUIET_THREAD}
                ],
            },
            evidence="The user sent Priya the renewal quote a week ago and asked for an answer by "
            "Sunday.",
            task_id="",
            now=sent.timestamp(),
        )
    return {"item": item.id, "thread": QUIET_THREAD, "deadline": "yesterday"}
