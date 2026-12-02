"""Docs: a Markdown document the user and Atlas both edit beside the chat, as Grok Bot's
WriteDocument makes one (.scratch/live-pages/issues/04). Every save is a version, and a save made
from an older version is refused rather than written over the newer one, for either of them."""

from fastapi.testclient import TestClient

from atlas.tools.registry import JsonObject
from tests.api.rpc import Rpc
from tests.api.test_ws_shares import path_of
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI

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


def test_a_shared_doc_downloads_with_the_user_s_newest_edit(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient
) -> None:
    """A Doc's card is the file Atlas wrote; sharing it, attaching it or saving it to Drive takes
    the Doc as it is now, the user's edit included."""
    written = _write(fake_openai, rpc, {"title": "Acme account plan", "body": PLAN})
    edited = PLAN + "\nLegal review takes three weeks.\n"
    rpc.call("doc.save", {"file_id": written["file"]["id"], "body": edited, "version": 1})

    share = rpc.call("share.create", {"file_id": written["file"]["id"], "expires_in_days": 7})
    downloaded = browser.get(path_of(share["share"]["url"]) + "?download=1")

    assert downloaded.status_code == 200
    assert downloaded.content.decode() == edited


def test_a_file_named_like_a_doc_that_doc_write_didn_t_make_stays_markdown(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    """Only doc_write makes a Doc; a cloud computer file called notes.doc.md opens as Markdown."""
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
