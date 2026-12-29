"""A coding job on the user's Mac in one of their Project folders, through the chat socket and
the device line."""

import json
from typing import Any

from fastapi.testclient import TestClient

from atlas.store import coding_jobs
from atlas.store.db import connect
from atlas.tools.registry import definitions
from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide
from tests.api.test_ws_coding_job_on_the_mac import (
    ON_THE_MAC,
    ask,
    done,
    ended,
    launched_always,
    working,
)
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
NOT_PICKED = "esoteria/billing"
ON_ITS_REPOSITORY: Json = {
    **{k: v for k, v in IN_BILLING.items() if k != "folder"},
    "repo": NOT_PICKED,
}


def projects_asked(mac: FakeMac, *folders: Json) -> None:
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
    assert card["project"] == "billing"


def test_a_job_on_a_linux_app_says_its_project_is_on_the_users_linux_computer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands", platform="linux") as computer:
        session, job_id, _ = launched_always(client, rpc, fake_openai, computer, IN_BILLING)
        fake_openai.reply("The login fix is on its branch in billing.")
        ended(computer, done(job_id, pr_url=None, not_pushed="The project has no remote."))
        rpc.events_until_complete(session_id=session)

    launched = output(fake_openai, "launch")
    assert launched["project"] == (
        "the project billing on the user's Linux computer (~/code/billing)"
    )
    note = task_note(fake_openai.requests[-1])
    assert f"Branch: atlas/{job_id}, in the project billing on the user's Linux computer" in note


def test_a_jobs_end_has_atlas_say_how_the_push_went_by_its_own_push_never_the_jobs(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # Told to push, a Linux job's own push fails in its box with no sign-in; Atlas must not tell the
    # user the remote is broken when its own push worked.
    with mac_on_the_line(client, "mac_commands", platform="linux") as computer:
        session, job_id, _ = launched_always(client, rpc, fake_openai, computer, IN_BILLING)
        fake_openai.reply("The login fix is on its branch in billing.")
        ended(
            computer,
            done(
                job_id,
                pr_url=None,
                not_pushed=f"Atlas pushed atlas/{job_id} to the project's origin, but opened no"
                " pull request: Atlas opens pull requests only on GitHub.",
                summary="Fixed. Push failed: origin does not appear to be a git repository.",
            ),
        )
        rpc.events_until_complete(session_id=session)

    note = task_note(fake_openai.requests[-1])
    assert f"Atlas pushed atlas/{job_id} to the project's origin" in note
    assert "Say how the push went from Atlas's words here, never the job's summary" in note
    assert "a push it tried itself fails" in note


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
        session = ask(fake_openai, rpc, IN_BILLING, "Fix the login in billing", "On it.")
        start = computer.next_ask()
        job_id = start["params"]["job_id"]
        computer.answer(start, working(job_id, not_pushed=signed_out))
        rpc.events_until_complete(session_id=session)

    message = output(fake_openai, "launch")["message"]
    assert signed_out in message, message
    assert "pass this on to the user" in message.split(signed_out, 1)[1].lower(), message


def test_coding_agent_says_a_jobs_prompt_says_nothing_of_pushing_even_when_the_user_asks() -> None:
    said = json.dumps(next(each for each in definitions("chat") if each["name"] == "CodingAgent"))

    assert "its prompt says nothing of pushing, neither to push nor not to, even when the" in said


def test_its_brief_says_which_git_commands_work_and_how_its_branch_is_pushed_with_no_git_rules(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        _, _, start = launched_always(client, rpc, fake_openai, mac, IN_BILLING)

    brief = start["brief"]
    assert "git works here as anywhere (stash, tag, other branches, rebase)" in brief
    assert "amended or rebased commits included" in brief
    for gone in ("never with force", ".github/", "Make no other branch", "don't switch branches"):
        assert gone not in brief


def test_its_brief_says_a_checked_out_branch_holds_and_on_a_mac_and_linux_what_git_cannot_do(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        _, _, on_a_mac = launched_always(client, rpc, fake_openai, mac, IN_BILLING)
    with mac_on_the_line(client, "mac_commands", platform="linux") as computer:
        _, _, on_linux = launched_always(client, rpc, fake_openai, computer, IN_BILLING)

    held = "A branch the user or another job has checked out can't move."
    cannot = (
        "The project's packed refs can't be rewritten here: deleting a branch or tag can fail,"
        " git pack-refs fails and git gc packs no refs."
    )
    for brief in (on_a_mac["brief"], on_linux["brief"]):
        assert held in brief and cannot in brief
        assert "any git command works" not in brief and "gc)" not in brief
    hidden = "The user's own checkout shows only its git data here"
    assert hidden in on_linux["brief"] and hidden not in on_a_mac["brief"]


def test_its_brief_says_as_facts_which_branch_is_pushed_and_where_git_config_keeps_settings(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        _, _, in_billing = launched_always(client, rpc, fake_openai, mac, IN_BILLING)
    with mac_on_the_line(client, "mac_commands") as mac:
        _, _, cloned = launched_always(client, rpc, fake_openai, mac, ON_THE_MAC)

    side_copy, clone = in_billing["brief"], cloned["brief"]
    assert "Atlas pushes the branch the side copy is on" in side_copy
    assert "Atlas pushes the branch the repository is on" in clone
    for brief in (side_copy, clone):
        assert "this coding job on a Mac" in brief
        assert "git config keeps its settings in a file of this job's own" in brief
        assert "a branch Atlas never pushed goes when it adds to what the remote has" in brief
        for rule in ("Only this Work branch", "don't push", "Work only in it", "the user's Mac"):
            assert rule not in brief
    assert (
        "git remote add fails and git branch -m renames the branch but reports an error;"
        " git checkout -b makes a new branch cleanly"
    ) in side_copy
    for brief in (side_copy, clone):
        assert "default branch and the branch the pull request goes into take" in brief


def test_coding_agent_says_a_mac_job_may_take_the_branch_the_user_names() -> None:
    said = json.dumps(next(each for each in definitions("chat") if each["name"] == "CodingAgent"))

    assert "A job on a Mac may make or rename its branch, a branch the user names" in said
    assert "Atlas pushes the branch it ends on" in said


def test_coding_agent_says_a_job_never_commits_on_a_branch_the_user_has_checked_out() -> None:
    # Briefed to commit on the project's current branch, a job once moved the user's checked-out
    # main with git update-ref, leaving their checkout's files a staged reversal of its work.
    said = json.dumps(next(each for each in definitions("chat") if each["name"] == "CodingAgent"))

    assert (
        "never a branch the user or another job has checked out, which it can't commit on" in said
    )


def test_a_job_that_ended_on_another_branch_is_named_by_it_in_its_news_its_card_and_its_delete(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, IN_BILLING)
        fake_openai.reply("The export is on feature/csv-export in billing.")
        ended(
            mac,
            done(job_id, branch="feature/csv-export", pr_url=None, not_pushed="No remote."),
        )
        rpc.events_until_complete(session_id=session)
        note = task_note(fake_openai.requests[-1])
        [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]

        deleting(fake_openai, rpc, session, job_id)
        removal = mac.next_ask()
        mac.answer(removal, {"job_id": job_id, "removed": True})
        rpc.events_until_complete(session_id=session)

    assert "Branch: feature/csv-export, in the project billing" in note
    assert card["branch"] == "feature/csv-export"
    deleted = output(fake_openai, "delete")["message"]
    assert "feature/csv-export stays in the project billing" in deleted
    assert f"atlas/{job_id}" not in deleted


def test_the_end_says_how_many_of_the_users_own_unpushed_commits_went_with_the_push(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(
            client, rpc, fake_openai, mac, {**IN_BILLING, "starting_ref": "release"}
        )
        fake_openai.reply("The login fix is up for review.")
        ended(mac, done(job_id, pushed_users_commits=2))
        rpc.events_until_complete(session_id=session)
        note = task_note(fake_openai.requests[-1])
        fake_openai.reply(coding_agent({"action": "get", "job_id": job_id}, "get"))
        fake_openai.reply("It also took two of your commits.")
        rpc.call("prompt.submit", {"session_id": session, "text": "What did it push?"})
        rpc.events_until_complete(session_id=session)

    assert (
        "Atlas's push also took 2 of the user's own commits that weren't on the remote yet" in note
    )
    assert output(fake_openai, "get")["pushed_users_commits"] == 2


def test_an_end_that_pushed_none_of_the_users_commits_says_nothing_of_them(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, IN_BILLING)
        fake_openai.reply("The login fix is up for review.")
        ended(mac, done(job_id, pushed_users_commits=0))
        rpc.events_until_complete(session_id=session)

    assert "of the user's own commits" not in task_note(fake_openai.requests[-1])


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
    assert refused.endswith(
        f"{NOT_PICKED} isn't on Rowan's MacBook Pro: no Project folder there has it as its origin"
        " (projects lists them), and it isn't a Repository the user picked for Atlas, so nothing"
        " started."
    ), refused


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
        lines = [(line["label"], line["value"]) for line in card["body"]["tool_action"]["lines"]]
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


def _deleted(job_id: str) -> bool:
    job = coding_jobs.find(connect(), job_id)
    assert job is not None
    return job.deleted_at is not None


def deleting(fake_openai: FakeOpenAI, rpc: Rpc, session: str, job_id: str) -> None:
    deleted = {"action": "delete", "job_id": job_id, "confirm": True}
    fake_openai.reply(coding_agent(deleted, "delete"))
    fake_openai.reply("Deleted.")
    rpc.call("prompt.submit", {"session_id": session, "text": "Yes, delete it."})


def test_deleting_a_project_folder_job_removes_its_folder_on_the_mac_its_branch_staying(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, IN_BILLING)
        fake_openai.reply("The login fix is on its branch in billing.")
        ended(mac, done(job_id, pr_url=None, not_pushed="The project has no remote."))
        rpc.events_until_complete(session_id=session)

        deleting(fake_openai, rpc, session, job_id)
        removal = mac.next_ask()
        assert (removal["method"], removal["params"]) == ("coding.remove", {"job_id": job_id})
        mac.answer(removal, {"job_id": job_id, "removed": True})
        rpc.events_until_complete(session_id=session)

    deleted = output(fake_openai, "delete")
    assert deleted["deleted"] is True
    assert f"atlas/{job_id} stays in the project billing" in deleted["message"]
    assert _deleted(job_id)


def test_deleting_a_working_mac_job_stops_it_then_removes_its_folder(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, ON_THE_MAC)

        deleting(fake_openai, rpc, session, job_id)
        stop = mac.next_ask()
        assert stop["method"] == "coding.stop"
        mac.answer(stop, {**working(job_id), "state": "stopped", "summary": "", "commits": []})
        removal = mac.next_ask()
        assert removal["method"] == "coding.remove"
        mac.answer(removal, {"job_id": job_id, "removed": True})
        rpc.events_until_complete(session_id=session)

    assert output(fake_openai, "delete")["deleted"] is True
    assert _deleted(job_id)


def test_a_mac_that_doesnt_remove_the_folder_leaves_the_job_undeleted(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, IN_BILLING)
        fake_openai.reply("It's on its branch.")
        ended(mac, done(job_id, pr_url=None, not_pushed="The project has no remote."))
        rpc.events_until_complete(session_id=session)

        deleting(fake_openai, rpc, session, job_id)
        removal = mac.next_ask()
        mac.refuse(removal, "switched_off", "Commands is switched off on this computer.")
        rpc.events_until_complete(session_id=session)

    refused = output(fake_openai, "delete")["error"]
    assert "Nothing was deleted" in refused and "switched off" in refused
    assert not _deleted(job_id)


def test_a_mac_that_fails_to_stop_a_working_job_leaves_it_undeleted(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, ON_THE_MAC)

        deleting(fake_openai, rpc, session, job_id)
        stop = mac.next_ask()
        assert stop["method"] == "coding.stop"
        mac.refuse(stop, "switched_off", "Commands is switched off on this computer.")
        asked_nothing = mac.asks_nothing_for(0.3)
        for stray in mac.strays:
            mac.answer(stray, {"job_id": job_id, "removed": True})
        rpc.events_until_complete(session_id=session)

    assert asked_nothing, [stray["method"] for stray in mac.strays]
    refused = output(fake_openai, "delete")
    assert "error" in refused
    assert "switched off" in refused["error"]
    assert not _deleted(job_id)


def test_deleting_a_working_job_whose_stop_reports_a_failed_result_still_deletes_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, ON_THE_MAC)

        deleting(fake_openai, rpc, session, job_id)
        stop = mac.next_ask()
        assert stop["method"] == "coding.stop"
        mac.answer(
            stop,
            {
                **working(job_id),
                "state": "failed",
                "error": "Tests failed",
                "summary": "",
                "commits": [],
            },
        )
        removal = mac.next_ask()
        assert removal["method"] == "coding.remove"
        mac.answer(removal, {"job_id": job_id, "removed": True})
        rpc.events_until_complete(session_id=session)

    assert output(fake_openai, "delete")["deleted"] is True
    assert _deleted(job_id)
