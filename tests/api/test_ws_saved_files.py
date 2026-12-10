"""`read_file` and `SearchFiles` over the session's saved results (`saved/`)."""

import pytest

from atlas.store import saved_results
from atlas.store.saved_results import saved_path
from atlas.tools.untrusted import FROM_OTHERS
from tests.api.rpc import Rpc
from tests.api.test_ws_web import ask
from tests.api.tool_runs import permitted_capabilities, run_tool
from tests.fakes.fake_openai import FakeOpenAI

NOW = 1_791_558_000.0


def test_chat_always_offers_reading_and_searching_files(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    assert {"Read", "SearchFiles"} <= set(permitted_capabilities(fake_openai, rpc))


def test_read_file_sees_only_this_sessions_saved_results(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    other = saved_results.save("another-session", "acme.com/pricing", "Team: $40", now=NOW)

    called = run_tool(fake_openai, rpc, "Read", {"path": saved_path(other.name)})

    assert called.result == {"error": "Nothing is saved in this session yet."}
    assert called.step["ok"] is False


def test_a_wrong_name_says_what_the_session_has_saved(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = rpc.call("session.create")["session_id"]
    saved = saved_results.save(session_id, "acme.com/pricing", "Team: $40", now=NOW)

    result = ask(fake_openai, rpc, session_id, "Read", {"path": "saved/notes.txt"})

    assert result == {"error": f"Nothing in this session is saved as 'notes'. Saved: {saved.name}."}


@pytest.mark.parametrize(
    "path", ["/etc/passwd", "~/.atlas/atlas.db", "credentials/cloud-computer.key", "../saved/x"]
)
def test_nothing_outside_atlass_folders_can_be_read(
    fake_openai: FakeOpenAI, rpc: Rpc, path: str
) -> None:
    called = run_tool(fake_openai, rpc, "Read", {"path": path})

    assert called.result == {
        "error": f"{path} isn't one of Atlas's files. Atlas has no cloud computer here, so its"
        " only files are in saved/ and notepad/."
    }


def test_read_file_reads_on_from_an_offset_and_says_when_it_is_past_the_end(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    path = saved_path(saved_results.save(session_id, "notes", "one\ntwo\nthree", now=NOW).name)

    read = ask(fake_openai, rpc, session_id, "Read", {"path": path, "offset": 2, "limit": 1})
    past = ask(fake_openai, rpc, session_id, "Read", {"path": path, "offset": 9})

    assert read == {
        "path": path,
        "content": "2|two",
        "total_lines": 3,
        "next_offset": 3,
        "message": f"Read lines 2–2 of 3 in {path}.",
        "untrusted": FROM_OTHERS,
    }
    assert past == {"error": f"offset 9 is past the end: {path} has 3 lines."}


def test_search_files_pages_through_many_matches(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = rpc.call("session.create")["session_id"]
    saved = saved_results.save(
        session_id, "leads", "\n".join(f"lead {n}: Acme" for n in range(30)), now=NOW
    )

    first = ask(fake_openai, rpc, session_id, "SearchFiles", {"pattern": "acme", "limit": 20})
    rest = ask(
        fake_openai,
        rpc,
        session_id,
        "SearchFiles",
        {"pattern": "acme", "offset": first["next_offset"]},
    )

    assert first["total"] == rest["total"] == 30
    assert len(first["matches"]) == 20
    assert first["message"] == "Found 30 matches in saved/; showing 1–20."
    assert [match["lines"] for match in rest["matches"]] == [
        f"{n + 1}:lead {n}: Acme" for n in range(20, 30)
    ]
    assert "next_offset" not in rest
    assert {match["path"] for match in first["matches"]} == {saved_path(saved.name)}


def test_search_files_counts_or_lists_the_files_that_match(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    leads = saved_path(saved_results.save(session_id, "leads", "Acme\nAcme\nGlobex", now=NOW).name)
    saved_results.save(session_id, "pricing", "Team: $40", now=NOW)

    counted = ask(
        fake_openai, rpc, session_id, "SearchFiles", {"pattern": "acme", "output_mode": "count"}
    )
    listed = ask(
        fake_openai,
        rpc,
        session_id,
        "SearchFiles",
        {"pattern": "acme", "output_mode": "files_only"},
    )

    assert counted["counts"] == {leads: 2}
    assert listed["files"] == [leads]


def test_search_files_finds_saved_results_by_name(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = rpc.call("session.create")["session_id"]
    page = saved_path(saved_results.save(session_id, "acme.com/pricing", "Team", now=NOW).name)
    saved_results.save(session_id, "terminal make report", "built", now=NOW)

    found = ask(
        fake_openai, rpc, session_id, "SearchFiles", {"pattern": "acme-*", "target": "files"}
    )

    assert found["files"] == [page]


def test_search_files_finds_nothing_or_refuses_a_pattern_that_isnt_one(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    nothing_saved = ask(fake_openai, rpc, session_id, "SearchFiles", {"pattern": "acme"})
    saved_results.save(session_id, "leads", "Globex", now=NOW)

    nothing_found = ask(fake_openai, rpc, session_id, "SearchFiles", {"pattern": "acme"})
    bad = ask(fake_openai, rpc, session_id, "SearchFiles", {"pattern": "("})

    assert nothing_saved["total"] == nothing_found["total"] == 0
    assert nothing_found["message"] == "Found nothing in saved/."
    assert bad["error"].startswith("That pattern isn't a valid regular expression")


def test_deleting_a_session_deletes_its_saved_results(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("Hi.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Hi")
    saved_results.save(session_id, "acme.com/pricing", "Team: $40", now=NOW)

    rpc.call("session.delete", {"session_id": session_id})

    assert saved_results.names(session_id) == []


def test_searching_a_saved_result_that_isnt_there_names_what_is(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    saved = saved_results.save(session_id, "leads", "Acme", now=NOW)

    result = ask(
        fake_openai, rpc, session_id, "SearchFiles", {"pattern": "acme", "path": "saved/x.txt"}
    )

    assert result == {"error": f"Nothing in this session is saved as 'x'. Saved: {saved.name}."}


def test_saved_whole_returns_a_cut_note_when_disk_write_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextlib import closing

    from atlas.memory.store import MemoryStore
    from atlas.store.db import connect
    from atlas.tools.registry import ToolContext
    from atlas.tools.saved import saved_whole
    from atlas.tools.tool_context import CatalogContext

    def fail(*_args: object, **_kwargs: object) -> object:
        raise OSError("disk full")

    monkeypatch.setattr(saved_results, "save", fail)
    with closing(connect()) as database:
        context = ToolContext(
            memory=MemoryStore(),
            database=database,
            session_id="s1",
            catalog=CatalogContext(offered=frozenset({"Read", "SearchFiles"})),
        )
        result = saved_whole(context, "shell output", "big text")

    assert "cut to fit" in str(result.get("note") or "")
