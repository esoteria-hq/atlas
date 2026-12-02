"""What Documents lists, by time window (`.scratch/documents/spec.md`): a brief for seven days and a
meeting's brief or write-up until the day after its meeting, in the rep's time zone. A document
that leaves the list is never deleted: it still opens."""

from datetime import UTC, datetime

from atlas import config
from tests.api.document_records import brief
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

WROTE = datetime(2026, 10, 1, tzinfo=UTC)


def listed(rpc: Rpc) -> set[str]:
    return {document["id"] for document in rpc.call("document.list")["documents"]}


def test_a_brief_is_listed_for_seven_days_and_still_opens_after(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    morning = brief("morning", for_date="2026-10-10", at=WROTE)
    clock.now = datetime(2026, 10, 16, 18, 0, tzinfo=UTC)  # 16 Oct, 23:30 in Kolkata
    assert morning in listed(rpc)
    clock.now = datetime(2026, 10, 16, 18, 31, tzinfo=UTC)  # 17 Oct, 00:01 in Kolkata
    assert morning not in listed(rpc)
    assert rpc.call("document.get", {"id": morning})["document"]["body"] == "Words"


def test_a_meetings_brief_and_write_up_stay_until_the_day_after_the_meeting(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    # The meeting is at 10:00 on 12 Oct in Kolkata, its brief written the day before.
    meeting = "2026-10-12T04:30:00+00:00"
    before = brief("pre", for_date="2026-10-11", at=WROTE, starts_at=meeting)
    after = brief("post", for_date="2026-10-12", at=WROTE, starts_at=meeting)
    clock.now = datetime(2026, 10, 13, 18, 0, tzinfo=UTC)  # 13 Oct, 23:30 in Kolkata
    assert {before, after} <= listed(rpc)
    clock.now = datetime(2026, 10, 13, 18, 31, tzinfo=UTC)  # 14 Oct, 00:01 in Kolkata
    assert not {before, after} & listed(rpc)
    assert rpc.call("document.get", {"id": after})["document"] is not None


def test_a_brief_for_no_meeting_keeps_the_seven_day_window(rpc: Rpc, clock: MovableClock) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    noted = brief("pre", for_date="2026-10-10", at=WROTE)
    clock.now = datetime(2026, 10, 16, 18, 0, tzinfo=UTC)
    assert noted in listed(rpc)
    clock.now = datetime(2026, 10, 16, 18, 31, tzinfo=UTC)
    assert noted not in listed(rpc)
