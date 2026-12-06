"""A coding job on the user's Mac, through the chat socket and the device line: "do it on my Mac"
starts any of the three coding agents there as one long-running job the desktop app runs in an
Atlas folder, approved once at launch by that computer's Execution setting (Never allow refuses,
Ask every time shows one card for the whole job, Always allow goes to Auto Review). The Mac tells
the engine over the device line when the job ends, which wakes the run as for the cloud computer,
and the card says Mac. Stop reaches the job there; follow-ups and the transcript work as on the
cloud computer. Atlas's coding agent's relay token there lives on while that Mac is on the line,
and lapses minutes after it leaves. A Linux app with Commands on takes a job as a Mac's does, and
a launch naming no computer goes to one of these before a Windows PC used later. A Mac that is
asleep, an app that is closed, or a Windows computer fails the launch with that reason and offers
the cloud computer (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md). What a job
there is handed (its model, the user's secrets and files) is in
`test_ws_coding_job_on_the_mac_handed`."""

import json
import time
from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient

from atlas import config, files_computer
from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.own_coding_agents import switch_on
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.test_ws_coding_jobs import (
    FIX,
    LAUNCH,
    RELAY,
    coding_agent,
    output,
    relay_status,
    renewed_since,
)
from tests.api.test_ws_coding_jobs import named as named
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note
from tests.fakes.reviewer import proposed, reviewed
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

ON_THE_MAC: Json = {**LAUNCH, "where": "mac"}
# Atlas's coding agent's coding skills (cloud_computer/coding_agent/skills/).
SKILLS = (
    "systematic-debugging",
    "test-driven-development",
    "code-review",
    "simplify-code",
    "spike",
    "fix-ci",
    "fix-merge-conflicts",
)
SHA = "b" * 40
PR = "https://github.com/acme/private/pull/12"


def _folder(job_id: str) -> str:
    return f"~/Atlas/coding-jobs/{job_id}"


def working(job_id: str, **said: Any) -> Json:
    return {"job_id": job_id, "state": "working", "folder": _folder(job_id), **said}


def done(job_id: str, **said: Any) -> Json:
    return {
        "job_id": job_id,
        "state": "done",
        "folder": _folder(job_id),
        "branch": f"atlas/{job_id}",
        "commits": [{"sha": SHA, "subject": "Stop the login redirect loop"}],
        "summary": "The session cookie was set after the redirect; it is set first now.",
        "pr_url": PR,
        "transcript": f"{_folder(job_id)}/transcript.jsonl",
        **said,
    }


def ended(mac: FakeMac, job: Json) -> None:
    """The Mac says the job ended; the engine answers that it kept it."""
    mac.socket.send_json({"type": "coding_job_ended", "job": job})
    assert mac.socket.receive_json() == {"type": "coding_job_heard", "job_id": job["job_id"]}


def ask(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json, said: str, reply: str) -> str:
    """The user asks; the model launches with `arguments` and then says `reply`. The session's id;
    the run's events are still to read."""
    fake_openai.reply(coding_agent(arguments))
    fake_openai.reply(reply)
    session = rpc.call("session.create")["session_id"]
    accepted = rpc.call("prompt.submit", {"session_id": session, "text": said})
    assert accepted["status"] == "streaming"
    return session


def launched_always(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    mac: FakeMac,
    arguments: Json = ON_THE_MAC,
) -> tuple[str, str, Json]:
    """A launch on a Mac set to Always allow, started there: its session, job id and start."""
    rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
    session = ask(
        fake_openai, rpc, arguments, "Fix the login loop on my Mac", "On it, on your Mac."
    )
    start = mac.next_ask()
    assert start["method"] == "coding.start"
    job_id = start["params"]["job_id"]
    mac.answer(start, working(job_id))
    rpc.events_until_complete(session_id=session)
    return session, job_id, start["params"]


def test_always_allow_reviews_the_launch_once_and_the_jobs_end_over_the_line_wakes_the_run(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, start = launched_always(client, rpc, fake_openai, mac)

        launched = output(fake_openai, "launch")
        assert launched["job_id"] == job_id
        assert "Rowan's MacBook Pro" in launched["message"]
        assert (start["agent"], start["repo"], start["prompt"]) == ("atlas", "acme/private", FIX)
        assert start["work_branch"] == f"atlas/{job_id}"
        # How the desktop pushes its branch there, with no git rules for the job, and that the job
        # has no GitHub sign-in to push.
        brief = start["brief"]
        assert f"atlas/{job_id}" in brief and "amended or rebased commits included" in brief
        assert "never with force" not in brief and ".github/" not in brief
        assert "no GitHub sign-in here" in brief and "A write anywhere else is refused" in brief
        # The coding skills the desktop gives the job in its folder, named as on the cloud computer.
        for skill in SKILLS:
            assert skill in brief
        assert start["attachments"] == []
        assert start["relay"]["base_url"] == RELAY and start["relay"]["token"]
        # Approved once, by Auto Review, as a job on the user's own computer.
        [review] = reviewed(fake_openai)
        call = proposed(review)
        assert (call["tool"], call["arguments"]["where"]) == ("CodingAgent", "mac")
        assert "user's own computer" in json.dumps(review)
        [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
        assert (card["where"], card["computer"], card["state"]) == ("mac", "Mac", "working")
        [task] = rpc.call("task.list", {"session_id": session})["tasks"]
        assert (task["status"], task["wait_reason"]) == ("waiting", "coding-job")
        assert not [r for r in fake_cloud_computer.requests if r.path.startswith("/coding/")]

        fake_openai.reply("The login fix is done; here's the pull request.")
        ended(mac, done(job_id))
        told = rpc.events_until_complete(session_id=session)

    assert told[-1]["payload"]["text"].startswith("The login fix is done")
    note = task_note(fake_openai.requests[-1])
    assert job_id in note and "done" in note and PR in note
    assert "Stop the login redirect loop" in note
    assert f"{_folder(job_id)}/transcript.jsonl on the user's Mac" in note
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert (card["where"], card["state"], card["pull_request"]) == (
        "mac",
        "done",
        {"url": PR, "state": "open"},
    )


def test_a_launch_the_mac_holds_waiting_shows_so_until_the_mac_starts_it_on_its_own(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        session = ask(
            fake_openai,
            rpc,
            ON_THE_MAC,
            "Fix the login loop on my Mac",
            "It starts after the other.",
        )
        start = mac.next_ask()
        job_id = start["params"]["job_id"]
        mac.answer(start, {"job_id": job_id, "state": "waiting", "folder": _folder(job_id)})
        rpc.events_until_complete(session_id=session)

        launched = output(fake_openai, "launch")
        assert "error" not in launched, launched
        assert launched["state"] == "waiting"
        assert "starts on its own" in launched["message"]
        # A waiting job hasn't started: live run 2026-11-12-23-44-44-22444 said "It's building
        # now" above its Waiting card.
        assert "started" not in launched["message"].lower()
        [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
        assert (card["where"], card["state"]) == ("mac", "waiting")

        # Each pass reads how a waiting job stands, until the Mac says it started.
        status = mac.next_ask()
        assert (status["method"], status["params"]) == ("coding.status", {"job_id": job_id})
        mac.answer(status, working(job_id))
        deadline = time.monotonic() + HANG_GUARD
        while rpc.call("coding_job.list", {"session_id": session})["cards"][0]["state"] != (
            "working"
        ):
            assert time.monotonic() < deadline, "the card never showed the job working"
            time.sleep(0.1)
        assert mac.asks_nothing_for(1.5), mac.strays

        fake_openai.reply("The login fix is done; here's the pull request.")
        ended(mac, done(job_id))
        told = rpc.events_until_complete(session_id=session)

    assert told[-1]["payload"]["text"].startswith("The login fix is done")


def test_a_start_that_says_no_pull_request_will_open_has_atlas_tell_the_user_as_it_starts(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    signed_out = (
        "GitHub's command-line tool (gh) isn't signed in on this computer, so unless the user"
        " signs in with `gh auth login` before the job ends, Atlas pushes its branch but opens no"
        " pull request."
    )
    with mac_on_the_line(client, "mac_commands", platform="linux") as computer:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        session = ask(fake_openai, rpc, ON_THE_MAC, "Fix the login loop", "On it.")
        start = computer.next_ask()
        job_id = start["params"]["job_id"]
        computer.answer(start, working(job_id, not_pushed=signed_out))
        rpc.events_until_complete(session_id=session)

    message = output(fake_openai, "launch")["message"]
    assert signed_out in message, message
    assert "pass this on to the user" in message.split(signed_out, 1)[1].lower(), message


def test_ask_every_time_shows_one_card_for_the_whole_job_and_allow_starts_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        ask(fake_openai, rpc, ON_THE_MAC, "Fix the login loop on my Mac", "It needs your yes.")
        rpc.events_until_complete()
        [card] = [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"]

        assert card["account"] == "Rowan's MacBook Pro"
        assert (card["always_allow"], card["never_allow"]) == (True, True)
        assert reviewed(fake_openai) == []
        assert mac.asks_nothing_for(0.3), mac.strays

        said = "The coding job is running on your Mac."
        started: dict[str, str] = {}
        fake_openai.reply(
            ToolCall(
                "SendToUser",
                lambda _: {"content": said, "coding_jobs": [started["job"]], "end_turn": True},
            )
        )
        decide(rpc, card, "approve")
        start = mac.next_ask()
        started["job"] = start["params"]["job_id"]
        assert start["method"] == "coding.start"
        mac.answer(start, working(start["params"]["job_id"]))

        assert updates_until_settled(rpc)[-1]["status"] == "sent"
        carried_on = rpc.events_until_complete()
        history = rpc.call("session.history", {"session_id": carried_on[-1]["session_id"]})
        assert history["messages"][-1]["text"] == said
        # One card for the job: nothing more is asked of the user or the Mac.
        assert mac.asks_nothing_for(0.3), mac.strays
        assert [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"] == []

        finished = "The login fix is done on your Mac."
        fake_openai.reply(ToolCall("SendToUser", {"content": finished, "end_turn": True}))
        ended(mac, done(start["params"]["job_id"]))
        told = rpc.events_until_complete()

    history = rpc.call("session.history", {"session_id": told[-1]["session_id"]})
    assert history["messages"][-1]["text"] == finished
    assert PR in task_note(fake_openai.requests[-1])


def test_a_new_projects_job_is_told_as_a_new_project_on_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    new_project = {**{k: v for k, v in ON_THE_MAC.items() if k != "repo"}, "new_repo": True}
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, start = launched_always(client, rpc, fake_openai, mac, new_project)
        fake_openai.reply("Your tool is built.")
        ended(mac, done(job_id, pr_url=None))
        rpc.events_until_complete(session_id=session)

    # The run is told a new project on the Mac, never the folder the desktop made it in.
    assert start["repo"] is None
    assert output(fake_openai, "launch")["project"] == "a new project on the user's Mac"
    assert "in a new project on the user's Mac." in task_note(fake_openai.requests[-1])
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    # The card names no folder: it is a new project's.
    assert card["project"] == "New project"


def test_a_picked_repositorys_job_starts_from_the_branch_the_launch_names(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        _, _, start = launched_always(
            client, rpc, fake_openai, mac, {**ON_THE_MAC, "starting_ref": "release"}
        )

    assert (start["repo"], start["folder"], start["starting_ref"]) == (
        "acme/private",
        None,
        "release",
    )


def test_never_allow_refuses_the_job_and_offers_the_cloud_computer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "never"})
        ask(fake_openai, rpc, ON_THE_MAC, "Fix the login loop on my Mac", "It's set to Never.")
        rpc.events_until_complete()

        assert mac.asks_nothing_for(0.3), mac.strays
    refused = output(fake_openai, "launch")["error"]
    assert "Never allow" in refused and "where: cloud_computer" in refused


def test_stop_reaches_the_job_on_the_mac_and_nothing_is_told(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac)
        [task] = rpc.call("task.list", {"session_id": session})["tasks"]
        requests = len(fake_openai.requests)

        assert rpc.call("task.stop", {"task_id": task["id"]})["accepted"]
        stop = mac.next_ask()
        assert (stop["method"], stop["params"]) == ("coding.stop", {"job_id": job_id})
        mac.answer(stop, {**working(job_id), "state": "stopped"})

        assert mac.asks_nothing_for(1.5), mac.strays
    assert len(fake_openai.requests) == requests
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert card["state"] == "stopped"


def test_the_chats_stop_ends_a_job_allowed_on_its_card_and_nothing_is_told(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session = ask(
            fake_openai, rpc, ON_THE_MAC, "Fix the login loop on my Mac", "It needs your yes."
        )
        rpc.events_until_complete()
        [card] = [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"]
        fake_openai.reply("The coding job is running on your Mac.")
        decide(rpc, card, "approve")
        start = mac.next_ask()
        job_id = start["params"]["job_id"]
        mac.answer(start, working(job_id))
        updates_until_settled(rpc)
        rpc.events_until_complete()
        requests = len(fake_openai.requests)

        # The turn that launched it completed: the chat's Stop still ends the job, on the Mac.
        asked = rpc.send("session.interrupt", {"session_id": session})
        stop = mac.next_ask()
        assert (stop["method"], stop["params"]) == ("coding.stop", {"job_id": job_id})
        mac.answer(stop, {**working(job_id), "state": "stopped"})
        assert rpc.answer(asked)["status"] == "interrupted"

        assert mac.asks_nothing_for(1.5), mac.strays
    # Stopped by the user: its end wakes nobody.
    time.sleep(1)
    assert len(fake_openai.requests) == requests
    [job] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert job["state"] == "stopped"


def test_a_mac_job_saves_what_it_shows_where_list_artifacts_finds_it_as_on_the_cloud_computer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # The round 3 verify's Mac job saved its screenshots in `screenshots/`, which nothing reads,
    # so list_artifacts answered none and Atlas went into its folder for them (run
    # 2026-11-12-21-41-51-87752, case 6). The desktop reads `atlas-artifacts/`, as the cloud
    # computer does, and the brief must say so.
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, start = launched_always(client, rpc, fake_openai, mac)

        brief = start["brief"]
        assert "atlas-artifacts/" in brief
        assert "naming each file you saved in atlas-artifacts/" in brief
        # Chrome's own sandbox can't start in the Mac's box (run 2026-11-12-23-39-36-5395).
        assert "--no-sandbox" in brief

        shot = {
            "path": f"{_folder(job_id)}/repo/atlas-artifacts/desktop.png",
            "kind": "image",
            "bytes": 227_721,
        }
        fake_openai.reply(coding_agent({"action": "list_artifacts", "job_id": job_id}, "shots"))
        fake_openai.reply("The pricing page is built; here is how it looks.")
        ended(mac, done(job_id, summary="Saved desktop.png in atlas-artifacts/.", artifacts=[shot]))
        rpc.events_until_complete(session_id=session)

    listed = output(fake_openai, "shots")
    assert listed["artifacts"] == [shot]


def test_a_follow_up_and_a_dump_go_to_the_same_job_on_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, start = launched_always(client, rpc, fake_openai, mac)
        fake_openai.reply("Done; the branch is pushed.")
        ended(mac, done(job_id, pr_url=None))
        rpc.events_until_complete(session_id=session)

        fake_openai.reply(
            coding_agent({"action": "reply", "job_id": job_id, "prompt": "Fix mobile too"}, "more")
        )
        fake_openai.reply("Sent it the mobile layout too.")
        rpc.call("prompt.submit", {"session_id": session, "text": "Also fix the mobile layout"})
        more = mac.next_ask()
        assert more["method"] == "coding.reply"
        assert (more["params"]["job_id"], more["params"]["prompt"]) == (job_id, "Fix mobile too")
        assert more["params"]["relay"]["token"] != start["relay"]["token"]
        mac.answer(more, working(job_id, restarted=True))
        rpc.events_until_complete(session_id=session)
        [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
        assert card["state"] == "working"

        fake_openai.reply(coding_agent({"action": "dump", "job_id": job_id}, "dump"))
        fake_openai.reply("It's still on the mobile layout.")
        rpc.call("prompt.submit", {"session_id": session, "text": "What is it doing now?"})
        dump = mac.next_ask()
        assert (dump["method"], dump["params"]) == ("coding.dump", {"job_id": job_id})
        mac.answer(dump, {"path": f"{_folder(job_id)}/transcript.jsonl", "bytes": 2048})
        rpc.events_until_complete(session_id=session)
        dumped = output(fake_openai, "dump")
        assert dumped["path"] == f"{_folder(job_id)}/transcript.jsonl"
        assert "Mac" in dumped["message"]
        assert "Read" in dumped["message"] and "Shell" not in dumped["message"]

        fake_openai.reply("The mobile layout is fixed too.")
        ended(mac, done(job_id, summary="The menu wrapped on narrow screens; fixed."))
        rpc.events_until_complete(session_id=session)

    note = task_note(fake_openai.requests[-1])
    assert "The menu wrapped on narrow screens" in note


def test_with_no_public_relay_address_the_mac_reaches_the_relay_through_the_engines_own(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # A Self-hosted Atlas: no route broker and no `model_relay:`, so no public address. The app
    # reads a path against the address it already reaches the engine at.
    config.save_line("model_relay", "null")
    relay = f"/model-relay/{config.profile_name()}/v1"
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, start = launched_always(client, rpc, fake_openai, mac)
        fake_openai.reply("Done.")
        ended(mac, done(job_id, pr_url=None))
        rpc.events_until_complete(session_id=session)
        fake_openai.reply(
            coding_agent({"action": "reply", "job_id": job_id, "prompt": "Fix mobile too"}, "more")
        )
        fake_openai.reply("Sent it the mobile layout too.")
        rpc.call("prompt.submit", {"session_id": session, "text": "Also fix the mobile layout"})
        more = mac.next_ask()
        mac.answer(more, working(job_id, restarted=True))
        rpc.events_until_complete(session_id=session)

    assert start["relay"]["base_url"] == relay and start["relay"]["token"]
    # On the key file's key its calls speak the Responses API.
    assert start["relay"]["wire"] == "responses"
    assert more["method"] == "coding.reply"
    assert more["params"]["relay"]["base_url"] == relay and more["params"]["relay"]["token"]


def test_get_reads_how_far_a_working_job_got_from_its_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    shot = {"path": "~/Atlas/coding-jobs/x/repo/atlas-artifacts/login.png", "kind": "image"}
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac)

        fake_openai.reply(coding_agent({"action": "get", "job_id": job_id}, "get"))
        fake_openai.reply("It has changed two files so far.")
        rpc.call("prompt.submit", {"session_id": session, "text": "How far has it got?"})
        status = mac.next_ask()
        assert (status["method"], status["params"]) == ("coding.status", {"job_id": job_id})
        changes = {"added": 12, "removed": 3, "files": 2}
        mac.answer(status, working(job_id, changes=changes, artifacts=[{**shot, "bytes": 2048}]))
        rpc.events_until_complete(session_id=session)
        got = output(fake_openai, "get")

        assert (got["job_id"], got["state"], got["where"]) == (job_id, "working", "mac")
        assert got["changes"] == changes
        assert got["artifacts"] == [{**shot, "bytes": 2048}]

        # A Mac whose Atlas predates the read says what it can't do: the last word is shown.
        fake_openai.reply(coding_agent({"action": "get", "job_id": job_id}, "again"))
        fake_openai.reply("It's still working.")
        rpc.call("prompt.submit", {"session_id": session, "text": "And now?"})
        mac.refuse(mac.next_ask(), "bad_request", "This computer can't do coding.status.")
        rpc.events_until_complete(session_id=session)
        again = output(fake_openai, "again")

        assert (again["state"], again["where"]) == ("working", "mac")
        assert "couldn't say" in again["note"]


def test_open_reads_a_mac_jobs_messages_and_steps_from_its_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    said: list[Json] = [
        {"role": "user", "text": FIX, "tools": []},
        {
            "role": "assistant",
            "text": "Reading the login handler.",
            "tools": [{"tool": "read", "status": "completed", "title": "src/login.py"}],
        },
    ]
    with mac_on_the_line(client, "mac_commands") as mac:
        _, job_id, _ = launched_always(client, rpc, fake_openai, mac)

        asked = rpc.send("coding_job.work", {"job_id": job_id})
        read = mac.next_ask()
        assert (read["method"], read["params"]) == ("coding.transcript", {"job_id": job_id})
        mac.answer(read, {"job_id": job_id, "entries": said, "cut": True})
        work = rpc.answer(asked)

        assert work["card"]["id"] == job_id and work["card"]["where"] == "mac"
        assert work["entries"] == [
            {"role": "user", "text": FIX, "steps": []},
            {
                "role": "assistant",
                "text": "Reading the login handler.",
                "steps": [{"tool": "read", "status": "completed", "title": "src/login.py"}],
            },
        ]
        assert (work["cut"], work["unavailable"]) == (True, None)

        # A Mac whose Atlas predates the read: the view says its steps can't be read.
        asked = rpc.send("coding_job.work", {"job_id": job_id})
        mac.refuse(mac.next_ask(), "bad_request", "This computer can't do coding.transcript.")
        refused = rpc.answer(asked)
        assert refused["entries"] == [] and "your Mac" in refused["unavailable"]

    # The Mac left the line: its card still shows, and why its steps can't be read.
    away = rpc.call("coding_job.work", {"job_id": job_id})
    assert away["card"]["id"] == job_id
    assert away["entries"] == [] and "your Mac" in away["unavailable"]


def test_open_writes_a_mac_jobs_paths_in_its_messages_and_summary_from_its_repository(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # The round 2 verify's Open view showed "Project folder: /Users/…/Atlas/coding-jobs/job-…/
    # repo/managed-deals-demo"; its steps already read from the repository (ticket 31).
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac)
        repository = f"/Users/maya/Atlas/coding-jobs/{job_id}/repo"
        said = (
            f"Project folder: `{repository}/managed-deals-demo`. Run `.venv/bin/python deals.py`"
            f" from {repository}"
        )
        fake_openai.reply("The deals table demo is done.")
        ended(mac, done(job_id, summary=said, pr_url=None))
        rpc.events_until_complete(session_id=session)

        asked = rpc.send("coding_job.work", {"job_id": job_id})
        read = mac.next_ask()
        mac.answer(read, {"job_id": job_id, "entries": [{"role": "assistant", "text": said}]})
        work = rpc.answer(asked)

    shown = "Project folder: `managed-deals-demo`. Run `.venv/bin/python deals.py` from ."
    assert work["entries"][-1]["text"] == shown
    assert work["summary"] == shown


def test_open_writes_a_mac_jobs_shortened_paths_and_temporary_folder_as_the_user_reads_them(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # The round 3 verify's Open view (run 2026-11-12-21-41-51-87752, case 3): the summary's
    # `cd .../job-…/repo` the job shortened itself, "Temp directory: /private/tmp/atlas-…", and
    # steps writing that temporary folder in their commands.
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac)
        temporary = f"/private/tmp/atlas-{job_id.removeprefix('job-')[:12]}"
        said = (
            f"Run it with `cd .../{job_id}/repo && ./run.sh`; tests are in"
            f" ~/Atlas/coding-jobs/{job_id}/repo/tests and {job_id}/repo/README.md says how."
            f" Temp directory: {temporary}"
        )
        steps = [
            {
                "tool": "bash",
                "status": "completed",
                "title": f"cd . ./run.sh > {temporary}/run1.out"
                f" 2> /tmp/atlas-{temporary[-12:]}/run1.err",
            }
        ]
        fake_openai.reply("The deals table demo is done.")
        ended(mac, done(job_id, summary=said, pr_url=None))
        rpc.events_until_complete(session_id=session)

        asked = rpc.send("coding_job.work", {"job_id": job_id})
        read = mac.next_ask()
        entry = {"role": "assistant", "text": said, "tools": steps}
        mac.answer(read, {"job_id": job_id, "entries": [entry]})
        work = rpc.answer(asked)

    shown = (
        "Run it with `cd . && ./run.sh`; tests are in tests and README.md says how."
        " Temp directory: a temporary folder"
    )
    assert work["summary"] == shown
    assert work["entries"][-1]["text"] == shown
    assert work["entries"][-1]["steps"][0]["title"] == (
        "cd . ./run.sh > run1.out in a temporary folder 2> run1.err in a temporary folder"
    )


def test_an_asleep_mac_or_a_closed_app_fails_the_launch_and_offers_the_cloud_computer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands"):
        pass  # The Mac was here once; now it sleeps, or Atlas is closed on it.
    ask(fake_openai, rpc, ON_THE_MAC, "Fix the login loop on my Mac", "Your Mac isn't reachable.")
    rpc.events_until_complete()

    refused = output(fake_openai, "launch")["error"]
    assert "asleep, or Atlas isn't running on it" in refused
    assert "where: cloud_computer" in refused


def test_a_windows_computer_takes_no_coding_job(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands", platform="windows") as computer:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        ask(fake_openai, rpc, ON_THE_MAC, "Fix it on my computer", "Not on Windows.")
        rpc.events_until_complete()

        assert computer.asks_nothing_for(0.3), computer.strays
    refused = output(fake_openai, "launch")["error"]
    assert "Windows" in refused and "where: cloud_computer" in refused


def test_a_linux_app_with_commands_on_takes_the_job_and_is_a_place_for_one(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands", platform="linux") as computer:
        fake_openai.reply(coding_agent({"action": "places"}, "places"))
        fake_openai.reply("Your computer.")
        rpc.submit(rpc.call("session.create")["session_id"], "Where can it run?")
        places = output(fake_openai, "places")["places"]
        session, job_id, start = launched_always(client, rpc, fake_openai, computer)

    assert (start["agent"], start["repo"], start["work_branch"]) == (
        "atlas",
        "acme/private",
        f"atlas/{job_id}",
    )
    assert output(fake_openai, "launch")["job_id"] == job_id
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert (card["where"], card["computer"], card["state"]) == ("mac", "computer", "working")
    [place] = [each for each in places if each["where"] != "cloud_computer"]
    assert (place["where"], place["device_id"], place["ready"], place["why_not"]) == (
        "mac",
        "mac-1",
        True,
        None,
    )


def test_a_job_on_a_linux_app_is_told_and_told_of_as_on_a_linux_computer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # As `atlas serve` says it on the server beside only a Linux app with Commands on.
    files_computer.engine_reads_on(None, beside_a_mac=False, linux_commands=True)
    with mac_on_the_line(client, "mac_commands", platform="linux") as computer:
        session, job_id, start = launched_always(client, rpc, fake_openai, computer)
        fake_openai.reply("The login fix is done.")
        ended(computer, done(job_id))
        rpc.events_until_complete(session_id=session)

    assert "handed you this coding job on a Linux computer." in start["brief"]
    note = task_note(fake_openai.requests[-1])
    assert f"{_folder(job_id)}/transcript.jsonl on the user's Linux computer" in note
    assert "user's Mac" not in note


def test_a_linux_job_is_told_to_screenshot_with_playwrights_headless_browser_and_reach_tcp(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # Full Chrome can't start in the Linux box, whose seccomp filter fails every local socket,
    # Chrome's single-instance one among them; Playwright's headless shell needs none.
    with mac_on_the_line(client, "mac_commands", platform="linux") as computer:
        _, _, on_linux = launched_always(client, rpc, fake_openai, computer)
    with mac_on_the_line(client, "mac_commands") as mac:
        _, _, on_a_mac = launched_always(client, rpc, fake_openai, mac)

    linux, mac_brief = on_linux["brief"], on_a_mac["brief"]
    assert "with Playwright's own headless browser" in linux
    assert "full Chrome can't start" in linux
    assert "Local sockets can't be opened here" in linux
    assert "over TCP on localhost" in linux
    assert "--no-sandbox" not in linux
    assert "--no-sandbox" in mac_brief
    assert "Local sockets" not in mac_brief


def test_a_launch_naming_no_computer_goes_to_the_mac_though_a_windows_pc_was_used_last(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with (
        mac_on_the_line(client, "mac_commands") as mac,
        mac_on_the_line(
            client, "mac_commands", device_id="pc-1", name="Desk PC", platform="windows"
        ) as pc,
    ):
        launched_always(client, rpc, fake_openai, mac)

        assert pc.asks_nothing_for(0.3), pc.strays
    [review] = reviewed(fake_openai)
    assert proposed(review)["arguments"]["device_id"] == "mac-1"


def test_the_users_claude_code_runs_on_the_mac_under_their_own_sign_in(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    switch_on()
    claude = {**ON_THE_MAC, "agent": "claude_code"}
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, start = launched_always(client, rpc, fake_openai, mac, claude)

        # No Claude API key asked for and no relay: the user's own sign-in on the Mac.
        assert start["agent"] == "claude_code" and start["relay"] is None
        [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
        assert (card["agent"], card["where"]) == ("Claude Code", "mac")

        # Remembered: the next Claude Code job goes to the Mac without asking where.
        unplaced = {key: value for key, value in claude.items() if key != "where"}
        ask(fake_openai, rpc, unplaced, "Use my Claude Code again", "It isn't installed there.")
        again = mac.next_ask()
        assert again["method"] == "coding.start" and again["params"]["agent"] == "claude_code"
        assert again["params"]["job_id"] != job_id
        mac.refuse(again, "not_found", "Claude Code isn't installed on this Mac.")
        rpc.events_until_complete()
    refused = output(fake_openai, "launch")["error"]
    assert "Claude Code isn't installed on this Mac" in refused
    assert "cloud computer" in refused and "Atlas's coding agent" in refused


def test_a_refused_key_on_the_mac_is_told_plainly_offering_the_cloud_computer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    switch_on()
    claude = {**ON_THE_MAC, "agent": "claude_code"}
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, claude)
        fake_openai.reply("Anthropic refused the key Claude Code uses on your Mac.")
        failed = {
            "job_id": job_id,
            "state": "failed",
            "folder": _folder(job_id),
            "error": "Anthropic refused the Claude API key.",
            "trouble": "bad_key",
        }
        ended(mac, failed)
        rpc.events_until_complete(session_id=session)

    note = task_note(fake_openai.requests[-1])
    assert "Claude Code's API key was refused on the user's Mac" in note
    assert "cloud computer" in note and "Atlas's coding agent" in note


def test_a_job_end_from_another_device_is_not_taken(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac)
        with mac_on_the_line(client, "mac_commands", device_id="mac-2", name="Other") as other:
            ended(other, done(job_id))
        time.sleep(1)
        [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
        assert card["state"] == "working"


def test_a_jobs_token_on_the_mac_is_renewed_while_its_mac_is_on_the_line(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, browser: TestClient, clock: MovableClock
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        _, _, start = launched_always(client, rpc, fake_openai, mac)
        token = start["relay"]["token"]
        fake_openai.reply("Still on it.")
        for _ in range(5):
            clock.now += timedelta(minutes=5)
            renewed_since(token, clock.now)
        assert relay_status(browser, token) == 200

    # The Mac went away: nothing shows the job still working, so its token lapses.
    clock.now += timedelta(minutes=16)
    time.sleep(1.5)
    assert relay_status(browser, token) == 401
