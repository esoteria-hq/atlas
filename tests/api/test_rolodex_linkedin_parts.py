"""LinkedIn's connections file in parts over /ws (`rolodex.upload_linkedin` with `continues`): a
part that lands after a reading read the parts before it waits on its own, says how many
connections it added, and the Connectors page still counts the whole file."""

from datetime import timedelta

from atlas.store import rolodex_log, rolodex_uploads
from atlas.store.rolodex_pages import ensure_folder
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

HEADER = "First Name,Last Name,Company\n"


def test_a_part_landing_after_a_reading_read_the_first_counts_its_own_connections(
    rpc: Rpc, clock: MovableClock
) -> None:
    ensure_folder()
    rpc.call(
        "rolodex.upload_linkedin", {"name": "Connections.csv", "text": HEADER + "Priya,Shah,NW\n"}
    )
    (first,) = rolodex_uploads.waiting()
    rolodex_log.add("upload", f"{first.id} read", at="2026-11-16 18:59")
    clock.now += timedelta(minutes=1)

    landed = rpc.call(
        "rolodex.upload_linkedin",
        {"name": "Connections.csv", "text": HEADER + "Tom,Reed,X\n", "continues": True},
    )

    assert landed == {"connections": 1}
    assert [upload.lines for upload in rolodex_uploads.waiting()] == [2]
    assert rpc.call("rolodex.linkedin_file")["connections"] == 2
