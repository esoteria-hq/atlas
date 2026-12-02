"""Every action of Grok Bot's CloudAgent that `CodingAgent` keeps, through the chat socket with the
pretend cloud computer and pretend GitHub: list (this chat's jobs or all, archived ones only when
asked), find_by_pr, models, repositories, places, get with change counts, a follow-up's mode,
rename, archive and unarchive, delete only after the user's yes, watch and adopt a job another
chat launched, list_artifacts, a launch's starting_ref, model and secret_names, the coding agent's
question coming back for a question card, the runaway notice, the GitHub connect card a launch on
an unreachable Repository names, and a profile with only a Mac
(.scratch/coding-agents/issues/20-the-coding-agent-tool-does-what-grok-bot-s-does.md)."""

import base64
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store.db import connect
from tests.api import picked_repository
from tests.api.cloud_computers import name_cloud_computer
from tests.api.fake_mac import mac_on_the_line
from tests.api.own_coding_agents import switch_on
from tests.api.picked_repository import commit
from tests.api.rpc import Rpc
from tests.api.test_ws_coding_job_on_the_mac import launched_always, working
from tests.api.test_ws_coding_jobs import LAUNCH, RELAY, coding_agent, output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, task_note

type Json = dict[str, Any]

github = picked_repository.github
fake_providers = picked_repository.fake_providers
picked = picked_repository.picked


@pytest.fixture
def cloud(picked: str) -> None:
    name_cloud_computer()
    _relay()


def _relay() -> None:
    from atlas import paths

    with paths.config_file().open("a") as written:
        written.write(f"model_relay: {RELAY}\n")


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json, call_id: str = "launch") -> str:
    """A new chat whose first turn makes one CodingAgent call: its session."""
    fake_openai.reply(coding_agent(arguments, call_id))
    fake_openai.reply("On it.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Please.")
    return session


def _then(fake_openai: FakeOpenAI, rpc: Rpc, session: str, arguments: Json, call_id: str) -> Json:
    """The chat's next turn makes one CodingAgent call; what it answered."""
    fake_openai.reply(coding_agent(arguments, call_id))
    fake_openai.reply("Done.")
    rpc.submit(session, "Go on.")
    return output(fake_openai, call_id)


def _finish(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    session: str,
    job_id: str,
    summary: str = "Fixed, with a test.",
) -> None:
    commit(fake_cloud_computer.coding_checkout(job_id), {"fix.py": summary + "\n"}, "Fix it")
    fake_openai.reply("It's done.")
    fake_cloud_computer.finish_coding_job(
        job_id, summary=summary, changes={"added": 12, "removed": 3, "files": 2}
    )
    rpc.events_until_complete(session_id=session)


@pytest.mark.usefixtures("cloud")
def test_list_is_this_chats_jobs_or_all_and_archived_ones_only_when_asked(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    first = _chat(fake_openai, rpc, {**LAUNCH, "title": "First"})
    first_id = output(fake_openai, "launch")["job_id"]
    _finish(fake_openai, rpc, fake_cloud_computer, first, first_id)
    second = _chat(fake_openai, rpc, {**LAUNCH, "title": "Second"})
    second_id = output(fake_openai, "launch")["job_id"]

    mine = _then(fake_openai, rpc, second, {"action": "list"}, "mine")
    everyone = _then(fake_openai, rpc, second, {"action": "list", "scope": "all"}, "all")

    assert [job["job_id"] for job in mine["jobs"]] == [second_id]
    assert mine["jobs"][0]["started_by"] == "this chat"
    assert [job["job_id"] for job in everyone["jobs"]] == [second_id, first_id]
    assert everyone["jobs"][1]["started_by"] == "another chat"
    assert everyone["jobs"][1]["changes"] == {"added": 12, "removed": 3, "files": 2}
    one = _then(fake_openai, rpc, second, {"action": "list", "scope": "all", "limit": 1}, "one")
    assert [job["job_id"] for job in one["jobs"]] == [second_id]

    archive = {"action": "archive", "job_id": first_id}
    assert "confirm: true" in _then(fake_openai, rpc, second, archive, "a")["error"]
    assert _then(fake_openai, rpc, first, archive, "b")["archived"] is True
    working = {"action": "archive", "job_id": second_id}
    assert "still working" in _then(fake_openai, rpc, second, working, "c")["error"]

    hidden = _then(fake_openai, rpc, second, {"action": "list", "scope": "all"}, "hidden")
    assert [job["job_id"] for job in hidden["jobs"]] == [second_id]
    shown = _then(
        fake_openai,
        rpc,
        second,
        {"action": "list", "scope": "all", "include_archived": True},
        "shown",
    )
    assert [(job["job_id"], job.get("archived")) for job in shown["jobs"]] == [
        (second_id, None),
        (first_id, True),
    ]
    back = {"action": "unarchive", "job_id": first_id}
    assert _then(fake_openai, rpc, first, back, "back")["archived"] is False
    again = _then(fake_openai, rpc, second, {"action": "list", "scope": "all"}, "again")
    assert len(again["jobs"]) == 2


@pytest.mark.usefixtures("cloud")
def test_get_says_change_counts_rename_is_verbatim_and_a_steer_reaches_the_running_turn(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _chat(fake_openai, rpc, LAUNCH)
    job_id = output(fake_openai, "launch")["job_id"]
    fake_cloud_computer.coding_jobs[job_id]["changes"] = {"added": 40, "removed": 1, "files": 3}

    got = _then(fake_openai, rpc, session, {"action": "get", "job_id": job_id}, "get")
    renamed = _then(
        fake_openai,
        rpc,
        session,
        {"action": "rename", "job_id": job_id, "title": "Login loop, take two"},
        "rename",
    )
    steer = {
        "action": "reply",
        "job_id": job_id,
        "prompt": "Keep the old cookie name.",
        "mode": "steer",
    }
    steered = _then(fake_openai, rpc, session, steer, "steer")

    assert (got["state"], got["changes"]) == ("working", {"added": 40, "removed": 1, "files": 3})
    assert renamed["title"] == "Login loop, take two"
    listed = _then(fake_openai, rpc, session, {"action": "list"}, "list")
    assert listed["jobs"][0]["title"] == "Login loop, take two"
    [reply] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/reply"]
    assert (reply["mode"], reply["text"]) == ("steer", "Keep the old cookie name.")
    assert "steered into its running turn" in steered["message"]
    # Still the one job, never restarted.
    assert len([r for r in fake_cloud_computer.requests if r.path == "/coding/start"]) == 1
    bad = {"action": "reply", "job_id": job_id, "prompt": "x", "mode": "shout"}
    assert "not one of" in _then(fake_openai, rpc, session, bad, "bad")["error"]


@pytest.mark.usefixtures("cloud")
def test_find_by_pr_names_the_job_and_who_started_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _chat(fake_openai, rpc, LAUNCH)
    job_id = output(fake_openai, "launch")["job_id"]
    _finish(fake_openai, rpc, fake_cloud_computer, session, job_id)
    pr_url = _then(fake_openai, rpc, session, {"action": "get", "job_id": job_id}, "get")["pr_url"]
    other = rpc.call("session.create")["session_id"]

    found = _then(fake_openai, rpc, other, {"action": "find_by_pr", "pr_url": pr_url + "/"}, "f")
    nobody = {"action": "find_by_pr", "pr_url": "https://github.com/acme/private/pull/1"}

    [job] = found["jobs"]
    assert (job["job_id"], job["started_by"]) == (job_id, "another chat")
    assert _then(fake_openai, rpc, other, nobody, "n")["jobs"] == []


def _both_told(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    chats: tuple[str, str],
    job_id: str,
    summary: str,
) -> None:
    """The job's run ends; the chat it is the run of and the chat watching it are each woken,
    in whichever order."""
    commit(fake_cloud_computer.coding_checkout(job_id), {"fix.py": summary + "\n"}, "Fix it")
    fake_openai.reply("It's done.")
    fake_openai.reply("It's done.")
    fake_cloud_computer.finish_coding_job(job_id, summary=summary)
    done = {rpc.events_until_complete()[-1]["session_id"] for _ in chats}
    assert done == set(chats)


@pytest.mark.usefixtures("cloud")
def test_watching_tells_another_chat_once_and_adopting_tells_it_of_every_later_run(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    launching = _chat(fake_openai, rpc, LAUNCH)
    job_id = output(fake_openai, "launch")["job_id"]
    watching = rpc.call("session.create")["session_id"]
    watched = _then(fake_openai, rpc, watching, {"action": "watch", "job_id": job_id}, "watch")
    assert "woken once" in watched["message"]
    stranger = {"action": "reply", "job_id": job_id, "prompt": "Also the logout."}
    assert "confirm: true" in _then(fake_openai, rpc, watching, stranger, "no")["error"]

    _both_told(fake_openai, rpc, fake_cloud_computer, (launching, watching), job_id, "Fixed.")

    told = [body for body in fake_openai.requests if "You watch this job" in task_note(body)]
    assert len(told) == 1 and job_id in task_note(told[0])
    assert "a chat with the user" in task_note(told[0])

    adopt = {"action": "watch", "job_id": job_id, "confirm": True}
    assert "Adopted" in _then(fake_openai, rpc, watching, adopt, "adopt")["message"]
    mine = _then(fake_openai, rpc, watching, {"action": "list"}, "mine")
    assert [job["job_id"] for job in mine["jobs"]] == [job_id]
    more = {"action": "reply", "job_id": job_id, "prompt": "Now the logout too."}
    _then(fake_openai, rpc, launching, more, "more")
    _both_told(
        fake_openai, rpc, fake_cloud_computer, (launching, watching), job_id, "Logout fixed too."
    )

    told = [body for body in fake_openai.requests if "You watch this job" in task_note(body)]
    assert len(told) == 2 and "Logout fixed too." in task_note(told[1])
    gone = _then(fake_openai, rpc, watching, {"action": "unwatch", "job_id": job_id}, "un")
    assert "No longer watching" in gone["message"]


@pytest.mark.usefixtures("cloud")
def test_delete_waits_on_the_users_yes_then_stops_the_job_and_removes_its_files(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _chat(fake_openai, rpc, LAUNCH)
    job_id = output(fake_openai, "launch")["job_id"]

    asked = _then(fake_openai, rpc, session, {"action": "delete", "job_id": job_id}, "ask")
    assert "question card" in asked["error"]
    assert fake_cloud_computer.coding_jobs[job_id]["state"] != "stopped"
    deleted = {"action": "delete", "job_id": job_id, "confirm": True}
    assert _then(fake_openai, rpc, session, deleted, "delete")["deleted"] is True

    assert fake_cloud_computer.coding_jobs[job_id]["state"] == "stopped"
    removed = [
        r.body["command"]
        for r in fake_cloud_computer.requests
        if "rm -rf" in str(r.body.get("command"))
    ]
    assert removed == [f"rm -rf ~/coding-jobs/{job_id} ~/coding-jobs/{job_id}.*"]
    listed = _then(fake_openai, rpc, session, {"action": "list", "include_archived": True}, "l")
    assert listed["jobs"] == []
    gone = _then(fake_openai, rpc, session, {"action": "get", "job_id": job_id}, "get")
    assert "No coding job" in gone["error"]


@pytest.mark.usefixtures("cloud")
def test_a_question_the_coding_agent_ends_on_comes_back_to_ask_with_a_question_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _chat(fake_openai, rpc, LAUNCH)
    job_id = output(fake_openai, "launch")["job_id"]
    [start] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]
    assert "Question for the user:" in start["brief"]

    _finish(
        fake_openai,
        rpc,
        fake_cloud_computer,
        session,
        job_id,
        "Found two login pages.\nQuestion for the user: Should the old /signin page go too?",
    )

    note = task_note(fake_openai.requests[-1])
    assert "It ended its turn asking the user: Should the old /signin page go too?" in note
    assert "question card" in note and "reply" in note
    assert "Changes: +12 −3, 2 files." in note
    got = _then(fake_openai, rpc, session, {"action": "get", "job_id": job_id}, "get")
    assert got["question"] == "Should the old /signin page go too?"


@pytest.mark.usefixtures("cloud")
def test_after_twenty_runs_in_a_row_nobody_started_the_end_carries_the_runaway_notice(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _chat(fake_openai, rpc, LAUNCH)
    job_id = output(fake_openai, "launch")["job_id"]
    with connect() as database:
        database.execute(
            "UPDATE coding_jobs SET unattended_runs=20, runs=21 WHERE job_id=?", (job_id,)
        )
        database.commit()

    _finish(fake_openai, rpc, fake_cloud_computer, session, job_id)

    assert "Runaway notice: this job has now run 20 times" in task_note(fake_openai.requests[-1])


@pytest.mark.usefixtures("cloud")
def test_models_repositories_places_and_artifacts_read_what_a_job_can_use(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    switch_on()
    session = rpc.call("session.create")["session_id"]

    claude = _then(fake_openai, rpc, session, {"action": "models", "agent": "claude_code"}, "m")
    atlas = _then(fake_openai, rpc, session, {"action": "models"}, "a")
    repositories = _then(fake_openai, rpc, session, {"action": "repositories"}, "r")
    none = _then(fake_openai, rpc, session, {"action": "repositories", "search": "zz"}, "n")
    places = _then(fake_openai, rpc, session, {"action": "places"}, "p")

    assert claude["models"] == ["opus", "sonnet", "haiku"]
    assert atlas["models"] == [] and "can't change" in atlas["message"]
    assert [each["repo"] for each in repositories["repositories"]] == ["acme/private"]
    assert none["repositories"] == [] and "AskToConnect" in none["message"]
    assert places["places"][0] == {
        "where": "cloud_computer",
        "name": "the cloud computer",
        "ready": True,
    }

    launch_session = _chat(fake_openai, rpc, LAUNCH)
    job_id = output(fake_openai, "launch")["job_id"]
    checkout = fake_cloud_computer.coding_checkout(job_id)
    (checkout / "atlas-artifacts").mkdir()
    (checkout / "atlas-artifacts" / "after.png").write_bytes(b"\x89PNG after")
    _finish(fake_openai, rpc, fake_cloud_computer, launch_session, job_id, "Saved after.png.")
    found = _then(
        fake_openai, rpc, launch_session, {"action": "list_artifacts", "job_id": job_id}, "art"
    )
    assert found["artifacts"] == [
        {"path": f"~/coding-jobs/{job_id}/atlas-artifacts/after.png", "kind": "image", "bytes": 10}
    ]


@pytest.mark.usefixtures("cloud")
def test_a_launch_takes_a_starting_ref_a_model_only_its_agent_takes_and_named_secrets(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    rpc.call("secret.save", {"name": "STRIPE_TEST_KEY", "value": "sk_test_dana0123456789"})
    session = rpc.call("session.create")["session_id"]

    no_branch = {**LAUNCH, "starting_ref": "release-9"}
    assert "has no branch release-9" in _then(fake_openai, rpc, session, no_branch, "r")["error"]
    assert "AskToConnect" in _then(fake_openai, rpc, session, no_branch, "r2")["error"]
    atlas_model = {**LAUNCH, "model": "gpt-5"}
    assert "can't change" in _then(fake_openai, rpc, session, atlas_model, "m")["error"]
    token = {**LAUNCH, "secret_names": ["GH_TOKEN"]}
    assert "GitHub token" in _then(fake_openai, rpc, session, token, "t")["error"]
    unknown = {**LAUNCH, "secret_names": ["NOPE_KEY"]}
    assert "RequestSecret" in _then(fake_openai, rpc, session, unknown, "u")["error"]
    assert not [r for r in fake_cloud_computer.requests if r.path == "/coding/start"]

    named = {**LAUNCH, "secret_names": ["STRIPE_TEST_KEY"], "starting_ref": "main"}
    launched = _then(fake_openai, rpc, session, named, "ok")

    [start] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]
    assert start["secrets"] == {"STRIPE_TEST_KEY": "sk_test_dana0123456789"}
    assert "sk_test_dana0123456789" not in json.dumps(launched)
    more = {"action": "reply", "job_id": launched["job_id"], "prompt": "Charge a test card."}
    _then(fake_openai, rpc, session, more, "more")
    [reply] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/reply"]
    assert reply["secrets"] == {"STRIPE_TEST_KEY": "sk_test_dana0123456789"}


@pytest.mark.usefixtures("cloud")
def test_a_launch_on_a_repository_not_picked_names_the_github_connect_card_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = rpc.call("session.create")["session_id"]

    refused = _then(fake_openai, rpc, session, {**LAUNCH, "repo": "acme/other"}, "x")

    assert "AskToConnect (connector github), once for this problem" in refused["error"]
    assert not [r for r in fake_cloud_computer.requests if r.path.startswith("/coding/")]


def test_on_a_profile_with_only_a_mac_a_job_runs_on_the_mac_and_get_reads_no_counts_yet(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, picked: str
) -> None:
    _relay()
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, start = launched_always(client, rpc, fake_openai, mac, LAUNCH)
        fake_openai.reply(coding_agent({"action": "get", "job_id": job_id}, "get"))
        fake_openai.reply("Done.")
        rpc.call("prompt.submit", {"session_id": session, "text": "Go on."})
        # The Mac says how the job stands, as one does while it works: nothing changed yet.
        status = mac.next_ask()
        assert (status["method"], status["params"]) == ("coding.status", {"job_id": job_id})
        mac.answer(status, working(job_id))
        rpc.events_until_complete(session_id=session)
        got = output(fake_openai, "get")
        places = _then(fake_openai, rpc, session, {"action": "places"}, "places")

    assert start["job_id"] == job_id
    assert (got["state"], got["where"]) == ("working", "mac")
    assert got["changes"] is None
    assert [(p["where"], p["ready"]) for p in places["places"]] == [("mac", True)]


@pytest.mark.usefixtures("cloud")
def test_a_pull_request_a_job_opened_with_no_card_is_a_result_in_todays_output(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = _chat(fake_openai, rpc, LAUNCH)
    job_id = output(fake_openai, "launch")["job_id"]
    _finish(fake_openai, rpc, fake_cloud_computer, session, job_id)

    results = rpc.call("trail.list", {"kind": "did"})["records"]

    [launch, result] = [record for record in results if job_id in record["id"]]
    assert launch["went_without_card"] is False
    assert result["id"] == f"coding-pr:{job_id}"
    assert result["went_without_card"] is True
    assert result["detail"].startswith("https://github.com/acme/private/pull/")
    assert result["by"]["kind"] == "asked"
    assert result.get("worth") is None
