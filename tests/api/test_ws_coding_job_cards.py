"""The coding job card, Grok Bot's `cursor-agent` card in Atlas's look: a message of Atlas's that
lists a job (SendToUser `coding_jobs`) shows its card under its words, which it never replaces,
naming the coding agent and where it runs, its state, the Repository or "New project", a branch
that reads as words, its change counts, its pull request and state, and the files it saved. It
changes live as the job moves (`coding_job.card`), reads back with `coding_job.list` in the chat
that launched or watches the job, its Stop ends that job, and its Open reads the job's own work
(`coding_job.work`)."""

import json
import time
from collections.abc import Callable
from typing import Any

import pytest

from atlas import config, paths
from tests.api.cloud_computers import name_cloud_computer
from tests.api.picked_repository import commit
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.test_ws_coding_jobs import LAUNCH, RELAY, coding_agent, output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, task_note
from tests.fakes.reviewer import blocked, review
from tests.waits import HANG_GUARD

type Json = dict[str, Any]


# The pull request the server opens for a done job in the picked Repository.
PR = "https://github.com/acme/private/pull/9"


@pytest.fixture(autouse=True)
def named(picked: str) -> None:
    name_cloud_computer()
    with paths.config_file().open("a") as written:
        written.write(f"model_relay: {RELAY}\n")


def cards_in(events: list[Json]) -> list[Json]:
    return [e["payload"]["card"] for e in events if e["type"] == "coding_job.card"]


def _launch_output(body: Json) -> Json:
    return json.loads(
        next(
            item["output"]
            for item in conversation(body)
            if item.get("call_id") == "launch" and item["type"] == "function_call_output"
        )
    )


def _shows_the_job(content: str) -> ToolCall:
    """Atlas's message about the job it just launched, listing the job so its card shows."""
    return ToolCall(
        "SendToUser",
        lambda body: {
            "content": content,
            "coding_jobs": [_launch_output(body)["job_id"]],
            "end_turn": True,
        },
        call_id="send",
    )


def _launched(
    fake_openai: FakeOpenAI, rpc: Rpc, launch: Json = LAUNCH
) -> tuple[str, str, list[Json]]:
    fake_openai.reply(coding_agent(launch))
    fake_openai.reply(_shows_the_job("I've handed the login fix to a coding job."))
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Fix the login loop in our site's repo")
    return session, output(fake_openai, "launch")["job_id"], events


def _listed(rpc: Rpc, session: str) -> Json:
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    return card


def _until_state(rpc: Rpc, session: str, state: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while (card := _listed(rpc, session))["state"] != state:
        assert time.monotonic() < deadline, card
        time.sleep(0.05)
    return card


def test_a_message_listing_the_job_shows_its_card_which_follows_the_job_to_its_end(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id, events = _launched(fake_openai, rpc)

    [first, *_] = cards_in(events)
    assert first == {
        "id": job_id,
        "session_id": session,
        "title": "Fix the login",
        "agent": "Atlas's coding agent",
        "where": "cloud_computer",
        "project": "acme/private",
        "state": "starting",
        # Atlas's own Work branch is an id, never shown.
        "branch": None,
        "changes": None,
        "pull_request": None,
        "artifacts": [],
        "started_at": first["started_at"],
    }
    # The message lists the job, so its card shows under the message's words.
    [sent] = [e["payload"] for e in events if e["type"] == "message.sent"]
    assert (sent["content"], sent["coding_jobs"]) == (
        "I've handed the login fix to a coding job.",
        [job_id],
    )
    history = rpc.call("session.history", {"session_id": session})["messages"]
    [stored] = [p for m in history for p in m["parts"] if p["kind"] == "message"]
    assert stored["coding_jobs"] == [job_id]
    assert _until_state(rpc, session, "working")["id"] == job_id

    checkout = fake_cloud_computer.coding_checkout(job_id)
    (checkout / "atlas-artifacts").mkdir()
    (checkout / "atlas-artifacts" / "after.png").write_bytes(b"\x89PNG after")
    fake_openai.reply("The login fix is done.")
    commit(checkout, {"login.py": "fixed\n"}, "Stop the loop")
    fake_cloud_computer.finish_coding_job(
        job_id,
        summary="Fixed; after.png shows it.",
        changes={"added": 12, "removed": 3, "files": 2},
    )
    told = rpc.events_until_complete(session_id=session)

    # Its end tells Atlas to list the job in the message that tells the user.
    assert "list its job_id in SendToUser coding_jobs" in task_note(fake_openai.requests[-1])
    ended = cards_in(told)[-1]
    assert ended["state"] == "done"
    assert ended["changes"] == {"added": 12, "removed": 3, "files": 2}
    assert ended["pull_request"] == {"url": PR, "state": "open"}
    [picture] = ended["artifacts"]
    assert {k: picture[k] for k in ("name", "kind", "bytes", "path")} == {
        "name": "after.png",
        "kind": "image",
        "bytes": 10,
        "path": f"~/coding-jobs/{job_id}/atlas-artifacts/after.png",
    }
    # Kept as a file of the chat's, which its tile shows.
    files = rpc.call("artifact.list", {"session_id": session})["files"]
    assert picture["file_id"] in [each["id"] for each in files]
    assert _listed(rpc, session) == ended
    # The coding agent behind Atlas's is never named.
    assert "OpenCode" not in json.dumps(cards_in(events + told))


def test_each_turn_of_a_chat_with_coding_jobs_tells_atlas_its_jobs(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """Grok Bot's card shows whenever Atlas talks about its job, so each turn of a chat with
    coding jobs names them (id, title, state): asked how it goes, the ids are at hand."""
    session, job_id, _ = _launched(fake_openai, rpc)
    _until_state(rpc, session, "working")
    empty = rpc.call("session.create")["session_id"]
    fake_openai.reply("Nothing running here.")
    rpc.submit(empty, "Anything running?")
    elsewhere = task_note(fake_openai.requests[-1])
    notes: list[str] = []
    for asked in ("How is it going?", "And now?"):
        fake_openai.reply("Still working on the login fix.")
        rpc.submit(session, asked)
        notes.append(task_note(fake_openai.requests[-1]))
    fake_cloud_computer.finish_coding_job(job_id, summary="Fixed it.")
    _until_state(rpc, session, "done")
    fake_openai.reply("It's done.")
    rpc.submit(session, "Done yet?")
    notes.append(task_note(fake_openai.requests[-1]))

    assert job_id not in elsewhere and "coding job" not in elsewhere.lower()
    for note, state in zip(notes, ("working", "working", "done"), strict=True):
        assert f"{job_id}: Fix the login ({state})" in note, note


def test_a_new_projects_card_says_new_project_never_its_folder(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    greenfield = {"action": "launch", "prompt": "Build a one-page site for Acme.", "new_repo": True}

    _, _, events = _launched(fake_openai, rpc, greenfield)

    card = cards_in(events)[0]
    assert (card["project"], card["branch"]) == ("New project", None)
    assert "coding-jobs" not in json.dumps(card)


def test_a_new_projects_chart_is_kept_for_its_card_at_its_end(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    greenfield = {"action": "launch", "prompt": "Chart the login times.", "new_repo": True}
    session, job_id, _ = _launched(fake_openai, rpc, greenfield)
    checkout = fake_cloud_computer.coding_checkout(job_id)
    (checkout / "atlas-artifacts").mkdir()
    (checkout / "atlas-artifacts" / "chart.png").write_bytes(b"\x89PNG chart")
    commit(checkout, {"chart.py": "plot()\n"}, "Chart it")
    fake_openai.reply("The chart is done.")

    fake_cloud_computer.finish_coding_job(job_id, summary="Saved chart.png.")
    rpc.events_until_complete(session_id=session)

    [chart] = _listed(rpc, session)["artifacts"]
    files = rpc.call("artifact.list", {"session_id": session})["files"]
    assert chart["file_id"] in [each["id"] for each in files]
    # Read as the job's own file, its owner checked: the task's lease has moved on by its end.
    reads = [r for r in fake_cloud_computer.requests if r.path in ("/files/read", "/coding/file")]
    assert [(r.path, r.body.get("job_id"), r.body["path"]) for r in reads] == [
        ("/coding/file", job_id, chart["path"])
    ]


def test_a_message_naming_a_job_this_chat_neither_launched_nor_watches_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, job_id, _ = _launched(fake_openai, rpc)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here it is.", "coding_jobs": [job_id]}, call_id="x")
    )
    fake_openai.reply("Sorry.")
    other = rpc.call("session.create")["session_id"]

    rpc.submit(other, "Show me that job.")

    refused = output(fake_openai, "x")
    assert "watch" in refused["error"] and job_id in refused["error"]
    assert rpc.call("coding_job.list", {"session_id": other})["cards"] == []


def test_a_message_talking_about_the_chats_job_shows_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The cloud verify run: 2 of 3 messages about a job went without its card (ticket 31).
    session, job_id, _ = _launched(fake_openai, rpc)
    said = "The coding job is still working on the login fix."
    fake_openai.reply(ToolCall("SendToUser", {"content": said}, call_id="bare"))
    fake_openai.reply(
        ToolCall("SendToUser", {"content": said, "coding_jobs": [job_id], "end_turn": True})
    )

    events = rpc.submit(session, "How's it going?")

    refused = output(fake_openai, "bare")
    assert job_id in refused["error"] and "coding_jobs" in refused["error"]
    sent = [e["payload"] for e in events if e["type"] == "message.sent"]
    assert [each["content"] for each in sent] == [said]
    assert {card["id"] for card in cards_in(events)} == {job_id}


def test_a_message_naming_a_job_by_its_title_lists_that_job(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, job_id, _ = _launched(fake_openai, rpc)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Fix the login has two commits so far."}, call_id="t")
    )
    fake_openai.reply("")

    rpc.submit(session, "How's it going?")

    assert job_id in output(fake_openai, "t")["error"]


def test_a_message_never_shows_a_jobs_id_or_folder(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    # Seen: "~/Atlas/coding-jobs/job-<hex>/repo" and "~/coding-jobs/job-<hex>" in messages.
    greenfield = {"action": "launch", "prompt": "Build a one-page site for Acme.", "new_repo": True}
    session, job_id, _ = _launched(fake_openai, rpc, greenfield)
    told = json.dumps(_launch_output(fake_openai.requests[-1]))
    assert "coding-jobs" not in told, "the run reads where the work is in words"
    for at, content in enumerate((f"It lives in ~/coding-jobs/{job_id}.", f"Its id is {job_id}.")):
        said = {"content": content, "coding_jobs": [job_id]}
        fake_openai.reply(ToolCall("SendToUser", said, call_id=f"in-{at}"))
        fake_openai.reply("")

        rpc.submit(session, "Where is it?")

        assert "title" in output(fake_openai, f"in-{at}")["error"]


def test_a_chat_watching_a_job_lists_its_card_and_can_show_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, job_id, _ = _launched(fake_openai, rpc)
    watching = rpc.call("session.create")["session_id"]
    fake_openai.reply(coding_agent({"action": "watch", "job_id": job_id}, "watch"))
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"content": "I'm following that job.", "coding_jobs": [job_id], "end_turn": True},
            call_id="send",
        )
    )

    events = rpc.submit(watching, "Keep an eye on the login fix.")

    [sent] = [e["payload"] for e in events if e["type"] == "message.sent"]
    assert sent["coding_jobs"] == [job_id]
    assert _listed(rpc, watching)["id"] == job_id


def test_open_reads_the_jobs_own_work_as_it_goes(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id, _ = _launched(fake_openai, rpc)
    _until_state(rpc, session, "working")
    fake_cloud_computer.said_in_coding_job(
        job_id,
        "Reading the login handler.",
        tools=[{"tool": "read", "status": "completed", "title": "src/login.py"}],
    )

    work = rpc.call("coding_job.work", {"job_id": job_id})

    assert work["card"]["id"] == job_id
    assert work["entries"][0]["role"] == "user"
    assert work["entries"][-1] == {
        "role": "assistant",
        "text": "Reading the login handler.",
        "steps": [{"tool": "read", "status": "completed", "title": "src/login.py"}],
    }
    assert work["unavailable"] is None


def test_open_writes_a_jobs_paths_in_its_messages_and_summary_from_its_repository(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id, _ = _launched(fake_openai, rpc)
    _until_state(rpc, session, "working")
    said = (
        f"Fixed in `/data/home/coding-jobs/{job_id}/src/login.py`; its tests run from"
        f" ~/coding-jobs/{job_id} with pytest. The transcript is"
        f" ~/coding-jobs/{job_id}.transcript.jsonl."
    )
    fake_cloud_computer.said_in_coding_job(job_id, said, tools=[])
    fake_openai.reply("The login fix is done.")
    fake_cloud_computer.finish_coding_job(job_id, summary=said)
    rpc.events_until_complete(session_id=session)

    work = rpc.call("coding_job.work", {"job_id": job_id})

    shown = (
        "Fixed in `src/login.py`; its tests run from . with pytest."
        " The transcript is the job's transcript."
    )
    assert work["entries"][-1]["text"] == shown
    assert work["summary"] == shown


def test_a_job_the_free_weeks_used_up_allowance_stopped_says_so_and_how_to_carry_on(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # The model relay refuses the job's calls at the limit, so its coding agent ends it failed:
    # the job is refused, not held
    # (docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md).
    session, job_id, _ = _launched(fake_openai, rpc)
    _until_state(rpc, session, "working")
    config.save_model_allowance(used_up=True)

    fake_cloud_computer.fail_coding_job(job_id, error="AI_APICallError: Payment Required")
    _until_state(rpc, session, "failed")

    assert rpc.call("coding_job.work", {"job_id": job_id})["summary"] == (
        "This coding job stopped because your free week's AI allowance is used up. Start a plan,"
        " then ask Atlas to run it again."
    )


def test_open_writes_a_jobs_paths_however_written_and_its_scratch_folder_in_words(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # The round 3 verifies' Open views: a path the job shortened itself (`cd .../job-…/repo`), and
    # steps writing its scratch folder `/data/home/coding-jobs/job-….tmp/opencode/…` (cloud run
    # 2026-11-12-21-48-16-18994, c5e-open-view-end). The Work branch is the real branch: kept.
    session, job_id, _ = _launched(fake_openai, rpc)
    _until_state(rpc, session, "working")
    said = (
        f"Ran `cd .../{job_id} && pytest`, then read {job_id}/README.md and listed {job_id}."
        f" The badge is /data/home/coding-jobs/{job_id}.tmp/badge.png, made in"
        f" ~/coding-jobs/{job_id}.tmp. Committed on `atlas/{job_id}`."
    )
    steps = [
        {"tool": "bash", "status": "completed", "title": f"cd ~/coding-jobs/{job_id} && ls"},
        {
            "tool": "bash",
            "status": "completed",
            "title": f"python3 shot.py --out /data/home/coding-jobs/{job_id}.tmp/opencode/hero.png",
        },
    ]
    fake_cloud_computer.said_in_coding_job(job_id, said, tools=steps)
    fake_openai.reply("The login fix is done.")
    fake_cloud_computer.finish_coding_job(job_id, summary=said)
    rpc.events_until_complete(session_id=session)

    work = rpc.call("coding_job.work", {"job_id": job_id})

    shown = (
        "Ran `cd . && pytest`, then read README.md and listed the job."
        " The badge is badge.png in the job's scratch folder, made in"
        f" the job's scratch folder. Committed on `atlas/{job_id}`."
    )
    assert work["summary"] == shown
    assert work["entries"][-1]["text"] == shown
    titles = [step["title"] for entry in work["entries"] for step in entry["steps"]]
    assert titles == [
        "cd . && ls",
        "python3 shot.py --out opencode/hero.png in the job's scratch folder",
    ]


def test_stop_on_the_card_ends_that_job_and_atlas_says_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # The user's own press on the card: Grok Bot's Stop goes straight to the coordinator, not
    # through the bot, and the verify run's "Stopped, as you asked" told them what they did.
    session, job_id, _ = _launched(fake_openai, rpc)
    asked = len(fake_openai.requests)
    fake_openai.reply("Stopped the login fix, as you asked.")

    stopped = rpc.call("coding_job.stop", {"job_id": job_id})["card"]

    assert (stopped["id"], stopped["state"]) == (job_id, "stopped")
    assert fake_cloud_computer.coding_jobs[job_id]["state"] == "stopped"
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        assert not [e for e in rpc.received() if e["type"] == "message.complete"]
        time.sleep(0.1)
    assert len(fake_openai.requests) == asked
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["status"] == "completed"
    assert _listed(rpc, session)["state"] == "stopped"
    # Pressed again, it answers the card as it stands.
    assert rpc.call("coding_job.stop", {"job_id": job_id})["card"]["state"] == "stopped"


def test_the_users_stop_of_the_chat_shows_its_job_stopped(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, _, _ = _launched(fake_openai, rpc)
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]

    assert rpc.call("task.stop", {"task_id": task["id"]})["accepted"]

    assert _listed(rpc, session)["state"] == "stopped"


def _allowed_on_its_card(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, str]:
    """A launch Auto Review held, allowed on its card: its executor starts the job under a turn
    that already answered, and Atlas's wake says so. The chat's session and the job's id."""
    review(fake_openai, blocked("Nobody asked for this coding job.", None))
    retry = {**LAUNCH, "request_approval": True, "block_reason": "Nobody asked for it."}
    fake_openai.reply(coding_agent(LAUNCH, "first"))
    fake_openai.reply(coding_agent(retry, "retry"))
    fake_openai.reply("It needs your approval first.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Fix the login loop in our site's repo")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    fake_openai.reply("The coding job has started.")
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    rpc.events_until_complete(session_id=session)
    return session, _listed(rpc, session)["id"]


def test_a_job_allowed_on_its_card_is_followed_and_its_end_wakes_the_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id = _allowed_on_its_card(fake_openai, rpc)

    # Its card follows the job, though the turn that started it had answered.
    assert _until_state(rpc, session, "working")["id"] == job_id
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "The login fix is done.", "end_turn": True})
    )
    commit(fake_cloud_computer.coding_checkout(job_id), {"login.py": "fixed\n"}, "Stop the loop")
    fake_cloud_computer.finish_coding_job(job_id, summary="Fixed.")
    rpc.events_until_complete(session_id=session)

    # Its end wakes the chat, as Grok Bot's cloud agent revives the bot, and the card shows done.
    assert _last_said(rpc, session) == "The login fix is done."
    assert PR in task_note(fake_openai.requests[-1])
    ended = _listed(rpc, session)
    assert (ended["state"], ended["pull_request"]) == ("done", {"url": PR, "state": "open"})


def test_the_chats_stop_ends_its_job_allowed_on_a_card_on_the_cloud_computer(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id = _allowed_on_its_card(fake_openai, rpc)
    requests = len(fake_openai.requests)

    assert rpc.call("session.interrupt", {"session_id": session})["status"] == "interrupted"

    assert fake_cloud_computer.coding_jobs[job_id]["state"] == "stopped"
    assert _listed(rpc, session)["state"] == "stopped"
    # Stopped by the user: its end wakes nobody.
    time.sleep(1)
    assert len(fake_openai.requests) == requests


def _last_said(rpc: Rpc, session: str) -> str:
    """What Atlas last said in the chat, through SendToUser as a woken turn speaks."""
    return rpc.call("session.history", {"session_id": session})["messages"][-1]["text"]


def test_a_file_the_job_saved_is_attached_to_a_message_after_its_end(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """Attaching a job's file hands it on as it is, no look into its folder: a screenshot and a
    zip the job saved were refused in live run 2026-11-12-23-44-44-22444. The new message's task
    attaches it before acting on the cloud computer at all, which the cloud computer refused as a
    task whose ownership it couldn't verify (live run 2026-11-13-00-59-37-48501)."""
    session, job_id = _ended_with(fake_openai, rpc, fake_cloud_computer, "site.zip", b"PK site")
    path = f"~/coding-jobs/{job_id}/atlas-artifacts/site.zip"
    fake_openai.reply(_attaches(path, "Here's the zip of the login fix.", job_id))
    asked = len(fake_cloud_computer.requests)

    rpc.submit(session, "Zip it up for me")

    outputs = [str(i["output"]) for i in conversation(fake_openai.requests[-1]) if "output" in i]
    assert not any("Couldn't attach" in each for each in outputs), outputs
    turn = [r.path for r in fake_cloud_computer.requests[asked:]]
    assert "/tasks/claim" not in turn, turn
    assert _sent_file(rpc, session, path)["name"] == "site.zip"


def test_the_same_shot_sent_from_another_path_is_the_file_at_that_path(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """The job copied its screenshot to Downloads, same name and bytes, and the task its end woke
    sent the copy: the send got the file the job's end had kept from the job's own folder, so its
    tile said the file isn't available (live run 2026-11-13-00-59-37-48501)."""
    shot = b"\x89PNG the weekly total"
    copy = "~/downloads/hours.png"
    fake_cloud_computer.file(copy, shot)

    session, _ = _ended_with(
        fake_openai,
        rpc,
        fake_cloud_computer,
        "hours.png",
        shot,
        told=lambda job_id: _attaches(copy, "Here's the screenshot.", job_id),
    )

    assert _sent_file(rpc, session, copy)["source_path"] == copy
    [kept] = _listed(rpc, session)["artifacts"]
    assert kept["file_id"] != _sent_file(rpc, session, copy)["id"]


def _ended_with(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    name: str,
    content: bytes,
    *,
    told: Callable[[str], ToolCall | str] = lambda _: "The login fix is done.",
) -> tuple[str, str]:
    """A chat whose job saved `name` and ended, the task its end woke answering with `told`: the
    chat and the job."""
    session, job_id, _ = _launched(fake_openai, rpc)
    _until_state(rpc, session, "working")
    checkout = fake_cloud_computer.coding_checkout(job_id)
    (checkout / "atlas-artifacts").mkdir()
    (checkout / "atlas-artifacts" / name).write_bytes(content)
    fake_openai.reply(told(job_id))
    fake_cloud_computer.finish_coding_job(job_id, summary=f"Fixed; {name} has it.")
    rpc.events_until_complete(session_id=session)
    _until_state(rpc, session, "done")
    return session, job_id


def _attaches(path: str, content: str, job_id: str) -> ToolCall:
    return ToolCall(
        "SendToUser",
        {
            "type": "attachment",
            "url": path,
            "content": content,
            "coding_jobs": [job_id],
            "end_turn": True,
        },
    )


def _sent_file(rpc: Rpc, session: str, path: str) -> Json:
    """The chat's file the last message's attachment `path` shows, as its tile finds it: the one
    published from that path (the desktop's `namedFile`)."""
    last = rpc.call("session.history", {"session_id": session})["messages"][-1]
    sent = [
        each["path"]
        for part in last["parts"]
        if part["kind"] == "message"
        for each in [*part["images"], *([part["attachment"]] if part["attachment"] else [])]
    ]
    assert path in sent, sent
    files = rpc.call("artifact.list", {"session_id": session})["files"]
    [found, *_] = [f for f in files if f["source_path"] == path] or [None]
    assert found is not None, [f["source_path"] for f in files]
    return found
