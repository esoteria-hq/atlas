"""Docs: a Markdown document the user and Atlas both edit beside the chat."""

import pytest
from fastapi.testclient import TestClient

from atlas.tools.registry import JsonObject
from tests.api.rpc import Rpc
from tests.api.test_ws_shares import path_of
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI, conversation

PLAN = "# Acme account plan\n\nRenewal is 14 March.\n"


def _write(fake_openai: FakeOpenAI, rpc: Rpc, args: JsonObject) -> JsonObject:
    return run_tool(fake_openai, rpc, "WriteDoc", args).result


def test_atlas_writes_a_doc_that_shows_in_the_chat_and_opens_beside_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    written = _write(fake_openai, rpc, {"title": "Acme account plan", "body": PLAN})

    assert written["file"]["kind"] == "doc", written
    assert written["file"]["name"] == "Acme account plan.doc.md"
    shown = rpc.call("doc.get", {"file_id": written["file"]["id"]})["doc"]
    assert (shown["title"], shown["version"], shown["body"], shown["by"]) == (
        "Acme account plan",
        1,
        PLAN,
        "atlas",
    )


def test_the_user_s_edit_is_a_version_atlas_reads_back(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    written = _write(fake_openai, rpc, {"title": "Acme account plan", "body": PLAN})
    edited = PLAN + "\nLegal review takes three weeks.\n"

    saved = rpc.call("doc.save", {"file_id": written["file"]["id"], "body": edited, "version": 1})

    assert saved["refused"] is None and saved["doc"]["version"] == 2
    read = run_tool(fake_openai, rpc, "ReadDoc", {"doc_id": written["doc_id"]}).result
    assert (read["body"], read["version"], read["by"]) == (edited, 2, "user")


def test_a_save_from_an_older_version_is_refused_for_atlas_and_for_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    written = _write(fake_openai, rpc, {"title": "Acme account plan", "body": PLAN})
    file_id, doc_id = written["file"]["id"], written["doc_id"]
    rpc.call("doc.save", {"file_id": file_id, "body": PLAN + "Mine.\n", "version": 1})

    late = _write(fake_openai, rpc, {"doc_id": doc_id, "version": 1, "body": PLAN + "Atlas's.\n"})
    stale = rpc.call("doc.save", {"file_id": file_id, "body": "Older tab.\n", "version": 1})

    assert "changed" in late["error"], late
    assert stale["refused"] and stale["doc"]["body"] == PLAN + "Mine.\n"
    updated = _write(
        fake_openai, rpc, {"doc_id": doc_id, "version": 2, "body": PLAN + "Mine.\nAtlas's.\n"}
    )
    assert updated["version"] == 3
    assert rpc.call("doc.get", {"file_id": file_id})["doc"]["body"] == PLAN + "Mine.\nAtlas's.\n"


def test_atlas_lists_its_docs_and_an_update_needs_the_version_it_read(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    written = _write(fake_openai, rpc, {"title": "Acme account plan", "body": PLAN})

    listed = run_tool(fake_openai, rpc, "ListDocs", {"query": "acme"}).result
    blind = _write(fake_openai, rpc, {"doc_id": written["doc_id"], "body": "Replaced.\n"})

    assert [doc["title"] for doc in listed["docs"]] == ["Acme account plan"]
    assert "version" in blind["error"], blind


@pytest.mark.usefixtures("served")
def test_a_shared_doc_downloads_with_the_user_s_newest_edit(
    fake_openai: FakeOpenAI, rpc: Rpc, hosted_rpc: Rpc, browser: TestClient
) -> None:
    written = _write(fake_openai, rpc, {"title": "Acme account plan", "body": PLAN})
    edited = PLAN + "\nLegal review takes three weeks.\n"
    rpc.call("doc.save", {"file_id": written["file"]["id"], "body": edited, "version": 1})

    share = hosted_rpc.call(
        "share.create", {"file_id": written["file"]["id"], "expires_in_days": 7}
    )
    downloaded = browser.get(path_of(share["share"]["url"]) + "?download=1")

    assert downloaded.status_code == 200
    assert downloaded.content.decode() == edited


def test_a_file_named_like_a_doc_that_doc_write_didn_t_make_stays_markdown(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import hashlib
    from contextlib import closing

    from atlas.store import published_files
    from atlas.store.db import connect

    written = _write(fake_openai, rpc, {"title": "Acme account plan", "body": PLAN})
    content = b"# Notes\n"
    with closing(connect()) as database:
        file = published_files.publish(
            database,
            task_id=written["file"]["task_id"],
            session_id=written["file"]["session_id"],
            name="notes.doc.md",
            content=content,
            digest=hashlib.sha256(content).hexdigest(),
            now=1,
        )

    assert file.kind == "markdown"


def test_doc_versions_historical_read_and_diff(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    written = _write(fake_openai, rpc, {"title": "Acme account plan", "body": PLAN})
    file_id = written["file"]["id"]
    edited = "# Acme account plan\n\nRenewal is 21 March.\nLegal review takes three weeks.\n"
    rpc.call("doc.save", {"file_id": file_id, "body": edited, "version": 1})

    history = rpc.call("doc.versions", {"file_id": file_id})
    assert history["doc_id"] == written["doc_id"]
    assert [(v["version"], v["by"]) for v in history["versions"]] == [(1, "atlas"), (2, "user")]

    v1 = rpc.call("doc.get", {"file_id": file_id, "version": 1})["doc"]
    v2 = rpc.call("doc.get", {"file_id": file_id})["doc"]
    assert v1["version"] == 1 and v1["body"] == PLAN
    assert v2["version"] == 2 and v2["body"] == edited
    assert rpc.call("doc.get", {"file_id": file_id, "version": 99})["doc"] is None

    compared = rpc.call("doc.diff", {"file_id": file_id, "from_version": 1, "to_version": 2})[
        "diff"
    ]
    assert compared["from_version"] == 1 and compared["to_version"] == 2
    assert compared["added"] == 2 and compared["removed"] == 1
    assert any(
        line == {"kind": "remove", "text": "Renewal is 14 March."} for line in compared["lines"]
    )
    assert any(
        line == {"kind": "add", "text": "Renewal is 21 March."} for line in compared["lines"]
    )
    assert (
        rpc.call("doc.diff", {"file_id": file_id, "from_version": 1, "to_version": 99})["diff"]
        is None
    )


def test_doc_batch_review_comments_reach_the_model_in_one_turn(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    written = _write(fake_openai, rpc, {"title": "Acme account plan", "body": PLAN})
    file_id = written["file"]["id"]
    session_id = written["file"]["session_id"]
    fake_openai.reply("Updated the renewal date and added legal timeline.")

    rpc.call(
        "prompt.submit",
        {
            "session_id": session_id,
            "text": "Apply 2 comments to Acme account plan",
            "review_comments": [
                {
                    "kind": "doc",
                    "file_id": file_id,
                    "quote": "Renewal is 14 March.",
                    "note": "Push the renewal date to 21 March.",
                    "version": 1,
                },
                {
                    "kind": "doc",
                    "file_id": file_id,
                    "quote": "# Acme account plan",
                    "note": "Add a short executive summary right under the title.",
                    "version": 1,
                },
            ],
        },
    )
    rpc.events_until_complete(session_id=session_id)

    [*_, said] = [
        str(item["content"])
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "message" and item.get("role") == "user"
    ]
    assert said.startswith('Apply 2 comments to Acme account plan\n\n<review_comments count="2">')
    assert f'target="doc" doc_id="{written["doc_id"]}"' in said
    assert 'quote: "Renewal is 14 March."' in said
    assert 'note: "Push the renewal date to 21 March."' in said
    assert 'note: "Add a short executive summary right under the title."' in said


def test_a_doc_written_by_a_knowledge_work_subagent_shows_in_the_parent_chat(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from contextlib import closing

    from atlas.store import trail
    from atlas.store.db import connect
    from tests.api.rpc import Json
    from tests.fakes.fake_openai import Hold, ToolCall, prompt_sent
    from tests.fakes.side_calls import is_side_call

    def is_child(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body)

    def is_parent(body: Json) -> bool:
        return not is_child(body) and not is_side_call(body)

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "knowledgeWork",
                "description": "Write account plan Doc",
                "prompt": "Write the Acme account plan Doc.",
            },
        ),
        when=is_parent,
    )
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "On it.", "end_turn": True}), when=is_parent
    )
    fake_openai.reply(
        ToolCall("WriteDoc", {"title": "Acme account plan", "body": PLAN}), when=is_child
    )
    child_done = Hold()
    fake_openai.reply(child_done, "Status: done\nWrote Acme account plan.", when=is_child)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Open Acme account plan.", "end_turn": True}),
        when=is_parent,
    )
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Make an Acme account plan Doc")
    child_done.release()
    rpc.events_until_complete(session_id=session)

    cards = rpc.call("artifact.list", {"session_id": session})["files"]
    assert [card["name"] for card in cards] == ["Acme account plan.doc.md"]
    assert cards[0]["reply_id"] is not None
    with closing(connect()) as database:
        made = [entry.text for entry in trail.files(database)]
    assert "Acme account plan" in made


def test_write_doc_moved_race_leaves_no_orphaned_file_or_summary(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextlib import closing
    from typing import Any

    from atlas import paths
    from atlas.store import docs, published_files
    from atlas.store.db import connect

    written = _write(fake_openai, rpc, {"title": "Acme account plan", "body": PLAN})
    doc_id = written["doc_id"]
    initial_file_id = written["file"]["id"]

    real_publish = published_files.publish

    def racing_publish(*args: Any, **kwargs: Any) -> published_files.PublishedFile:
        published = real_publish(*args, **kwargs)
        docs.save(
            args[0],
            doc_id,
            body=PLAN + "\nUser edit landed first.\n",
            by="user",
            after=1,
            now=2.0,
        )
        return published

    monkeypatch.setattr(published_files, "publish", racing_publish)

    raced = _write(
        fake_openai,
        rpc,
        {
            "doc_id": doc_id,
            "version": 1,
            "body": PLAN + "\nAtlas stale edit.\n",
            "summary": "Orphaned summary that must not persist.",
        },
    )

    assert "changed" in raced["error"], raced
    with closing(connect()) as database:
        file_ids = [row[0] for row in database.execute("SELECT id FROM published_files").fetchall()]
        summaries = database.execute("SELECT file_id FROM document_summaries").fetchall()
    assert file_ids == [initial_file_id]
    assert summaries == []
    assert [p.name for p in paths.published_dir().iterdir()] == [initial_file_id]


def test_missing_doc_errors_reference_list_docs(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    write_missing = _write(fake_openai, rpc, {"doc_id": "missing-doc", "version": 1, "body": PLAN})
    assert "ListDocs" in write_missing["error"]
    assert "doc_list" not in write_missing["error"]

    read_missing = run_tool(fake_openai, rpc, "ReadDoc", {"doc_id": "missing-doc"}).result
    assert "ListDocs" in read_missing["error"]
    assert "doc_list" not in read_missing["error"]
