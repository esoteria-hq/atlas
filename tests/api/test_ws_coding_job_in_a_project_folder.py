"""A coding job on the user's Mac in one of their Project folders, through the chat socket and the
device line: `CodingAgent` launch with `folder` (the path `projects` gives) starts the job in a side
copy of that project, from the branch `starting_ref` names or its current one; a `repo` that isn't
a Repository the user picked is the Project folder whose origin names it, asked of the Mac first;
the card names the folder and the job's card the project by its name
(.scratch/self-hosted-coding/issues/04-a-coding-job-works-in-a-project-folder.md)."""

from typing import Any

from fastapi.testclient import TestClient

from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide
from tests.api.test_ws_coding_job_on_the_mac import ask, done, ended, launched_always, working
from tests.api.test_ws_coding_job_project_folders import BILLING, NOTES
from tests.api.test_ws_coding_jobs import FIX, coding_agent, output
from tests.api.test_ws_coding_jobs import named as named
from tests.fakes.fake_openai import FakeOpenAI, task_note

type Json = dict[str, Any]

IN_BILLING: Json = {
    "action": "launch",
    "prompt": FIX,
    "folder": "~/code/billing",
    "title": "Fix the login",
    "where": "mac",
}
# A GitHub repository the user never picked for Atlas, which their billing project's origin names.
NOT_PICKED = "esoteria/billing"
ON_ITS_REPOSITORY: Json = {
    **{k: v for k, v in IN_BILLING.items() if k != "folder"},
    "repo": NOT_PICKED,
}


def projects_asked(mac: FakeMac, *folders: Json) -> None:
    """The engine asks the Mac for the user's Project folders first; it answers `folders`."""
    asked = mac.next_ask()
    assert (asked["method"], asked["params"]) == ("coding.projects", {})
    mac.answer(asked, {"folders": list(folders), "cut": False, "not_allowed": []})


def test_a_launch_with_a_folder_starts_the_job_in_a_side_copy_of_that_project(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, start = launched_always(client, rpc, fake_openai, mac, IN_BILLING)
        fake_openai.reply("The login fix is on its branch in billing.")
        ended(mac, done(job_id, pr_url=None, not_pushed="The project has no remote."))
        rpc.events_until_complete(session_id=session)

    assert (start["folder"], start["repo"], start["starting_ref"]) == ("~/code/billing", None, None)
    assert "side copy" in start["brief"] and f"atlas/{job_id}" in start["brief"]
    launched = output(fake_openai, "launch")
    assert launched["project"] == "the project billing on the user's Mac (~/code/billing)"
    note = task_note(fake_openai.requests[-1])
    assert f"Branch: atlas/{job_id}, in the project billing on the user's Mac" in note
    assert "The project has no remote." in note
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    # The project by its name, never its folder's path.
    assert card["project"] == "billing"


def test_the_branch_it_names_is_the_side_copys_start(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        _, _, start = launched_always(
            client, rpc, fake_openai, mac, {**IN_BILLING, "starting_ref": "release"}
        )

    assert start["starting_ref"] == "release"


def test_a_repository_not_picked_is_the_project_folder_its_origin_names(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        session = ask(fake_openai, rpc, ON_ITS_REPOSITORY, "Fix billing on my Mac", "On it.")
        projects_asked(mac, NOTES, BILLING)
        start = mac.next_ask()
        assert start["method"] == "coding.start"
        mac.answer(start, working(start["params"]["job_id"]))
        rpc.events_until_complete(session_id=session)

    assert (start["params"]["folder"], start["params"]["repo"]) == ("~/code/billing", None)
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert card["project"] == "billing"


def test_a_repository_no_project_folder_belongs_to_is_refused_as_not_on_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        ask(fake_openai, rpc, ON_ITS_REPOSITORY, "Fix billing on my Mac", "It isn't there.")
        projects_asked(mac, NOTES)
        rpc.events_until_complete()
        assert mac.asks_nothing_for(0.3), mac.strays

    refused = output(fake_openai, "launch")["error"]
    assert f"{NOT_PICKED} isn't on Rowan's MacBook Pro" in refused


def test_a_repository_several_project_folders_belong_to_asks_which(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    other_copy = {**BILLING, "name": "billing-old", "path": "~/old/billing-old"}
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        ask(fake_openai, rpc, ON_ITS_REPOSITORY, "Fix billing on my Mac", "Which one?")
        projects_asked(mac, BILLING, other_copy)
        rpc.events_until_complete()
        assert mac.asks_nothing_for(0.3), mac.strays

    refused = output(fake_openai, "launch")["error"]
    assert "~/code/billing" in refused and "~/old/billing-old" in refused
    assert "folder" in refused and "which" in refused


def test_a_picked_repository_on_the_mac_is_cloned_as_before_never_looked_for(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    on_the_picked = {**ON_ITS_REPOSITORY, "repo": "acme/private"}
    with mac_on_the_line(client, "mac_commands") as mac:
        _, _, start = launched_always(client, rpc, fake_openai, mac, on_the_picked)

    assert (start["repo"], start["folder"]) == ("acme/private", None)


def test_ask_every_time_names_the_folder_on_its_one_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        ask(fake_openai, rpc, ON_ITS_REPOSITORY, "Fix billing on my Mac", "It needs your yes.")
        projects_asked(mac, BILLING)
        rpc.events_until_complete()
        [card] = [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"]
        lines = [(line["label"], line["value"]) for line in card["tool_action"]["lines"]]
        assert ("Folder", "~/code/billing") in lines
        assert mac.asks_nothing_for(0.3), mac.strays

        fake_openai.reply("The coding job is running on your Mac.")
        decide(rpc, card, "approve")
        start = mac.next_ask()
        assert start["method"] == "coding.start"
        mac.answer(start, working(start["params"]["job_id"]))
        rpc.events_until_complete()

    assert (start["params"]["folder"], start["params"]["repo"]) == ("~/code/billing", None)


def test_a_folder_with_a_repository_or_a_new_project_is_refused_before_anything_is_asked(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        ask(fake_openai, rpc, {**IN_BILLING, "new_repo": True}, "Fix billing", "Hm.")
        rpc.events_until_complete()
        assert mac.asks_nothing_for(0.3), mac.strays

    assert "folder" in output(fake_openai, "launch")["error"]


def test_a_folder_on_the_cloud_computer_is_refused_plainly(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    on_the_cloud = {k: v for k, v in IN_BILLING.items() if k != "where"}
    fake_openai.reply(coding_agent(on_the_cloud))
    fake_openai.reply("It's on your Mac.")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Fix billing"})
    rpc.events_until_complete(session_id=session)

    refused = output(fake_openai, "launch")["error"]
    assert "where: mac" in refused
