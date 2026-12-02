"""Each Open item is its own record: the list reads as one line per item, one item reads as its
block with its own version, a write conflicts only when that same item changed and returns the new
version, sources can be taken off, and an item's notes are kept current rather than appended."""

import json
from collections.abc import Callable
from contextlib import closing
from typing import Any

from atlas.store import observations, tasks
from atlas.store.db import connect
from atlas.tools import registry
from tests.api.open_item_steps import perform
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

BLOCK = (
    "## {heading}{id}\n"
    "- Done when: {heading} is settled\n"
    "- Deadline: none\n"
    "- Opened: 2026-10-09\n"
    "- People: Kush Thakker\n"
    "- Whose move: them\n"
    "- Tracking: active\n"
    "- Next check: 2026-10-12 09:00 (Kush said he'd confirm by Monday)\n"
)


def call(fake: FakeOpenAI, rpc: Rpc, session: str, **args: Any) -> dict[str, Any]:
    return perform(fake, rpc, session, args)


def new_item(fake: FakeOpenAI, rpc: Rpc, session: str, heading: str, extra: str = "") -> str:
    made = call(
        fake,
        rpc,
        session,
        action="write",
        block=BLOCK.format(heading=heading, id="") + extra,
        evidence="Kush's email.",
    )
    return made["item"]["id"]


def block_of(item_id: str, heading: str, extra: str = "") -> str:
    return BLOCK.format(heading=heading, id=f" (id: {item_id})") + extra


def session_of(rpc: Rpc) -> str:
    return rpc.call("session.create")["session_id"]


def test_two_runs_writing_different_items_both_succeed(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    first, second = session_of(rpc), session_of(rpc)
    intro = new_item(fake_openai, rpc, first, "Kush's intro call")
    pilot = new_item(fake_openai, rpc, second, "Priya's pilot")
    intro_version = call(fake_openai, rpc, first, action="read", id=intro)["version"]
    pilot_version = call(fake_openai, rpc, second, action="read", id=pilot)["version"]

    wrote_intro = call(
        fake_openai,
        rpc,
        first,
        action="write",
        block=block_of(intro, "Kush's intro call, moved"),
        version=intro_version,
        evidence="Kush moved it.",
    )
    wrote_pilot = call(
        fake_openai,
        rpc,
        second,
        action="write",
        block=block_of(pilot, "Priya's pilot, signed"),
        version=pilot_version,
        evidence="Priya signed.",
    )

    assert "error" not in wrote_intro and "error" not in wrote_pilot
    assert wrote_intro["item"]["text"] == "Kush's intro call, moved"
    assert wrote_pilot["item"]["text"] == "Priya's pilot, signed"


def test_a_write_returns_the_new_version_and_the_next_write_needs_no_read(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    intro = new_item(fake_openai, rpc, session, "Kush's intro call")
    version = call(fake_openai, rpc, session, action="read", id=intro)["version"]
    first = call(
        fake_openai,
        rpc,
        session,
        action="write",
        block=block_of(intro, "Kush's intro call, moved"),
        version=version,
        evidence="Kush moved it.",
    )
    assert first["version"] != version
    second = call(
        fake_openai,
        rpc,
        session,
        action="write",
        block=block_of(intro, "Kush's intro call, booked"),
        version=first["version"],
        evidence="Kush booked it.",
    )
    assert second["item"]["text"] == "Kush's intro call, booked"


def test_a_write_to_an_item_changed_since_it_was_read_is_refused_with_its_current_version(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    intro = new_item(fake_openai, rpc, session, "Kush's intro call")
    stale = call(fake_openai, rpc, session, action="read", id=intro)["version"]
    moved = call(
        fake_openai,
        rpc,
        session,
        action="write",
        block=block_of(intro, "Kush's intro call, moved"),
        version=stale,
        evidence="Kush moved it.",
    )

    refused = call(
        fake_openai,
        rpc,
        session,
        action="write",
        block=block_of(intro, "Kush's intro call, cancelled"),
        version=stale,
        evidence="Kush cancelled.",
    )

    assert f"version {moved['version']}" in refused["error"]
    assert "Kush's intro call, moved" in refused["error"]


def test_reading_the_list_gives_one_line_per_open_item(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    ids = [
        new_item(fake_openai, rpc, session, heading)
        for heading in ("Kush's intro call", "Priya's pilot", "Dana's renewal")
    ]

    listed = call(fake_openai, rpc, session, action="read")["open_items"]

    lines = [line for line in listed.splitlines() if line.startswith("- ")]
    assert len(lines) == 3
    assert {line.split(":", 1)[0].removeprefix("- ") for line in lines} == set(ids)
    assert "Done when" not in listed


def test_an_items_line_in_the_list_says_its_deadline(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    made = call(
        fake_openai,
        rpc,
        session,
        action="write",
        block=BLOCK.format(heading="Hooli quote due Wednesday noon", id="").replace(
            "- Deadline: none", "- Deadline: 2026-10-14 12:00"
        ),
        evidence="Marco's email.",
    )

    listed = call(fake_openai, rpc, session, action="read")["open_items"]

    # Live 2026-11-11 (run 2026-11-11-08-19-27-57767): the line gave only the heading, "due
    # Wednesday noon", and on a Wednesday Atlas told the user the deadline had passed.
    line = next(line for line in listed.splitlines() if line.startswith(f"- {made['item']['id']}"))
    assert "deadline: 2026-10-14 12:00" in line


def test_one_item_reads_as_its_whole_block_with_its_version(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    intro = new_item(fake_openai, rpc, session, "Kush's intro call")

    found = call(fake_openai, rpc, session, action="read", id=intro)

    assert f"## Kush's intro call (id: {intro})" in found["block"]
    assert "- Next check: 2026-10-12 09:00 (Kush said he'd confirm by Monday)" in found["block"]
    assert found["version"] == 1


SOURCES = "- Sources: mail.thread · gmail-1 · thread-a; mail.thread · gmail-1 · thread-b\n"


def test_a_source_can_be_taken_off(fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock) -> None:
    session = session_of(rpc)
    intro = new_item(fake_openai, rpc, session, "Kush's intro call", SOURCES)
    version = call(fake_openai, rpc, session, action="read", id=intro)["version"]

    wrote = call(
        fake_openai,
        rpc,
        session,
        action="write",
        block=block_of(intro, "Kush's intro call"),
        version=version,
        remove_sources=["mail.thread · gmail-1 · thread-a"],
        evidence="Thread a was about something else.",
    )

    assert [ref["resource"] for ref in wrote["item"]["source_refs"]] == ["thread-b"]


def test_a_source_is_taken_off_by_a_write_naming_only_it(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    # Live 2026-11-11 (run 2026-11-11-07-20-38-64200): a write with the id and remove_sources
    # alone was refused twice with "Start the block with its heading".
    session = session_of(rpc)
    intro = new_item(
        fake_openai, rpc, session, "Kush's intro call", SOURCES + "\nKush is OOO Fri.\n"
    )
    version = call(fake_openai, rpc, session, action="read", id=intro)["version"]

    wrote = call(
        fake_openai,
        rpc,
        session,
        action="write",
        id=intro,
        version=version,
        remove_sources=["mail.thread · gmail-1 · thread-a"],
        evidence="Thread a was about something else.",
    )

    assert [ref["resource"] for ref in wrote["item"]["source_refs"]] == ["thread-b"]
    assert wrote["item"]["notes"] == "Kush is OOO Fri."


def test_a_31st_source_pushes_out_the_oldest_but_the_first_and_the_write_says_which(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    thirty = "; ".join(f"ci.run · github-1 · run-{n}" for n in range(30))
    item = new_item(fake_openai, rpc, session, "CI on main", f"- Sources: {thirty}\n")
    version = call(fake_openai, rpc, session, action="read", id=item)["version"]

    wrote = call(
        fake_openai,
        rpc,
        session,
        action="write",
        block=block_of(item, "CI on main", "- Sources: ci.run · github-1 · run-30\n"),
        version=version,
        evidence="Another red run.",
    )

    resources = [ref["resource"] for ref in wrote["item"]["source_refs"]]
    assert len(resources) == 30
    assert "run-0" in resources, "the item's founding source stays"
    assert "run-1" not in resources and "run-30" in resources
    assert "ci.run · github-1 · run-1" in wrote["note"]


def test_notes_are_rewritten_not_appended(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    intro = new_item(fake_openai, rpc, session, "Kush's intro call", "\nKush offered Tue or Wed.\n")
    version = call(fake_openai, rpc, session, action="read", id=intro)["version"]
    call(
        fake_openai,
        rpc,
        session,
        action="write",
        block=block_of(intro, "Kush's intro call", "\nBooked for Wed 10:00; invite sent.\n"),
        version=version,
        evidence="Kush picked Wednesday.",
    )

    found = call(fake_openai, rpc, session, action="read", id=intro)["block"]

    assert "Booked for Wed 10:00; invite sent." in found
    assert "Kush offered Tue or Wed." not in found


def test_one_line_can_be_changed_by_a_snippet(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    intro = new_item(fake_openai, rpc, session, "Kush's intro call")
    version = call(fake_openai, rpc, session, action="read", id=intro)["version"]

    wrote = call(
        fake_openai,
        rpc,
        session,
        action="write",
        id=intro,
        old_string="- Whose move: them",
        new_string="- Whose move: user",
        version=version,
        evidence="Kush asked Jordan to pick a time.",
    )

    assert wrote["item"]["waiting_on"] == "user"
    assert wrote["item"]["text"] == "Kush's intro call"


def test_a_next_check_reason_may_hold_brackets(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    block = BLOCK.format(heading="Kush's intro call", id="").replace(
        "(Kush said he'd confirm by Monday)", "(Kush said Monday (his time))"
    )
    made = call(fake_openai, rpc, session, action="write", block=block, evidence="Kush's email.")
    assert made["item"]["check_reason"] == "Kush said Monday (his time)"


def test_a_long_heading_is_refused_saying_its_limit_and_where_the_rest_goes(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    refused = call(
        fake_openai,
        rpc,
        session,
        action="write",
        block=BLOCK.format(heading="Kush " * 40, id=""),
        evidence="Kush's email.",
    )
    assert "120" in refused["error"] and "notes" in refused["error"]


def test_every_limit_a_write_is_held_to_is_in_the_description() -> None:
    tool = next(t for t in registry.definitions("proactive") if t["name"] == "UpdateOpenItems")
    described = str(tool["description"])
    for limit in (
        "120 characters",
        "300 characters",
        "2,000 characters",
        "30 sources",
        "why, at most 500 characters",
        "each at most 200 characters",
    ):
        assert limit in described, limit
    assert "evidence" in described.lower()


def test_a_made_up_id_on_a_new_items_heading_is_dropped_and_atlas_gives_its_own(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    made = call(
        fake_openai,
        rpc,
        session,
        action="write",
        block=BLOCK.format(heading="Kush's intro call", id=" (id: kush-intro)"),
        evidence="Kush's email.",
    )
    assert made["item"]["text"] == "Kush's intro call"
    assert made["item"]["id"] != "kush-intro"
    assert "kush-intro" not in made["block"]


def test_an_empty_id_on_a_new_items_heading_is_left_out_of_its_name(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    # Live 2026-11-11 (run 2026-11-11-06-55-30-15941): every new item was named
    # "... (id: ) (id: 3e17…)".
    session = session_of(rpc)
    made = call(
        fake_openai,
        rpc,
        session,
        action="write",
        block=BLOCK.format(heading="Revised quote owed to Marco", id=" (id: )"),
        evidence="Marco's email.",
    )
    assert made["item"]["text"] == "Revised quote owed to Marco"
    assert "(id: )" not in made["block"]


def test_a_whole_block_written_without_notes_says_the_notes_it_left_off(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    intro = new_item(fake_openai, rpc, session, "Kush's intro call", "\nKush offered Tue or Wed.\n")
    version = call(fake_openai, rpc, session, action="read", id=intro)["version"]

    wrote = call(
        fake_openai,
        rpc,
        session,
        action="write",
        block=block_of(intro, "Kush's intro call, moved"),
        version=version,
        evidence="Kush moved it.",
    )

    assert wrote["item"]["notes"] == ""
    assert "Kush offered Tue or Wed." in wrote["note"], "the notes it dropped, to write back"


def test_a_source_left_off_the_sources_line_is_said_to_stay_and_how_to_take_it_off(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    intro = new_item(fake_openai, rpc, session, "Kush's intro call", SOURCES)
    version = call(fake_openai, rpc, session, action="read", id=intro)["version"]

    wrote = call(
        fake_openai,
        rpc,
        session,
        action="write",
        id=intro,
        old_string="mail.thread · gmail-1 · thread-a; ",
        new_string="",
        version=version,
        evidence="Thread a was about something else.",
    )

    # Live 2026-11-11 (run 2026-11-11-06-55-30-15941): the reply said the source was gone.
    assert [ref["resource"] for ref in wrote["item"]["source_refs"]] == ["thread-a", "thread-b"]
    assert "mail.thread · gmail-1 · thread-a" in wrote.get("note", "")
    assert "remove_sources" in wrote["note"]


def test_a_whole_block_whose_sources_line_leaves_one_off_says_it_stays(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    intro = new_item(fake_openai, rpc, session, "Kush's intro call", SOURCES)
    version = call(fake_openai, rpc, session, action="read", id=intro)["version"]

    wrote = call(
        fake_openai,
        rpc,
        session,
        action="write",
        block=block_of(intro, "Kush's intro call", "- Sources: mail.thread · gmail-1 · thread-b\n"),
        version=version,
        evidence="Thread a was about something else.",
    )

    # Live 2026-11-11 (run 2026-11-11-08-07-09-37529): a whole block with deal-7 deleted from
    # its Sources line kept deal-7 and said nothing.
    assert [ref["resource"] for ref in wrote["item"]["source_refs"]] == ["thread-a", "thread-b"]
    assert "mail.thread · gmail-1 · thread-a" in wrote.get("note", "")
    assert "remove_sources" in wrote["note"]


def _run_observed(resource: str, args: dict[str, Any]) -> Callable[[dict[str, Any]], Any]:
    """`args`, called by a run an email change on `resource` started."""

    def made(request: dict[str, Any]) -> dict[str, Any]:
        with closing(connect()) as database:
            (running,) = database.execute(
                "SELECT id FROM tasks WHERE status='running' ORDER BY created_at DESC LIMIT 1"
            ).fetchone()
            task = tasks.find(database, running)
            assert task is not None
            root = tasks.root(database, task)
            change = observations.Observation(
                "mail.changed", "acme-mail", resource, f"v-{root.id}", 0.0, {}
            )
            receipt = observations.receive(database, change, 0.0)
            database.execute(
                "UPDATE proactive_observations SET task_id=?,admitted=1 WHERE id=?",
                (root.id, receipt.id),
            )
        return args

    return made


def test_a_source_taken_off_stays_off_though_the_run_was_started_by_it(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = session_of(rpc)
    sources = "- Sources: mail.changed · acme-mail · thread-x; mail.thread · gmail-1 · thread-b\n"
    intro = new_item(fake_openai, rpc, session, "Kush's intro call", sources)
    version = call(fake_openai, rpc, session, action="read", id=intro)["version"]

    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            _run_observed(
                "thread-x",
                {
                    "action": "write",
                    "block": block_of(intro, "Kush's intro call"),
                    "version": version,
                    "remove_sources": ["mail.changed · acme-mail · thread-x"],
                    "evidence": "Thread x was about another deal.",
                },
            ),
        )
    )
    fake_openai.reply("Done.")
    rpc.submit(session, "Thread x isn't about Kush's call; take it off.")
    wrote = next(
        json.loads(part["output"])
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )

    assert [ref["resource"] for ref in wrote["item"]["source_refs"]] == ["thread-b"]
    assert "thread-x" not in wrote["block"]
