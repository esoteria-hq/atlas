"""Deleting a file on the cloud computer moves it to the trash once Auto Review lets it, and a
cloud computer still on the release before the home folder is asked again without the task folder
it doesn't know."""

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.reviewer import blocked, proposed, review, reviewed


def test_a_deleted_file_goes_to_the_trash(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("~/uploads/old leads.csv", b"Acme")

    called = run_tool(fake_openai, rpc, "DeleteFile", {"path": "~/uploads/old leads.csv"})

    assert called.result["message"] == (
        "Deleted ~/uploads/old leads.csv: it is in the cloud computer's trash, which nothing "
        "restores from and which is emptied after 30 days."
    )
    assert fake_cloud_computer.trashed == ["~/uploads/old leads.csv"]
    (asked,) = [r for r in fake_cloud_computer.requests if r.path == "/files/delete"]
    assert asked.body["folder"].startswith("chats/")
    [review_asked] = reviewed(fake_openai)
    call = proposed(review_asked)
    assert (call["tool"], call["arguments"]) == ("DeleteFile", {"path": "~/uploads/old leads.csv"})
    assert call["account"] == "the cloud computer"
    # A delete in Atlas's own workspace is its working, never a line on What Atlas did.
    assert [r for r in rpc.call("trail.list", {"kind": "did"})["records"] if not r["answer"]] == []


def test_a_delete_auto_review_blocks_deletes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("~/uploads/old leads.csv", b"Acme")
    review(fake_openai, blocked("Nobody asked to delete the leads file.", None))

    called = run_tool(fake_openai, rpc, "DeleteFile", {"path": "~/uploads/old leads.csv"})

    assert called.result["category"] == "auto_review_blocked"
    assert fake_cloud_computer.trashed == []


def test_a_notepad_page_or_a_saved_result_is_never_deleted_this_way(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()

    page = run_tool(fake_openai, rpc, "DeleteFile", {"path": "notepad/plan.md"})
    saved = run_tool(fake_openai, rpc, "DeleteFile", {"path": "saved/x.txt"})

    assert "not Notepad pages" in page.result["error"]
    assert saved.result["error"].startswith("saved/ is read only")
    assert fake_cloud_computer.trashed == []


def test_a_cloud_computer_on_the_older_release_is_asked_again_without_the_task_folder(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.before_the_home_folder = True

    called = run_tool(fake_openai, rpc, "WriteFile", {"path": "work/leads.csv", "content": "A"})

    assert "error" not in called.result
    writes = [r.body for r in fake_cloud_computer.requests if r.path == "/files/write"]
    assert [body.get("folder") for body in writes] == [
        "chats/Perform WriteFile with these requested",
        None,
    ]
