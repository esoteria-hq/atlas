"""A coding job in the user's real repository: the picked Repository comes to the cloud computer
with its history, fetched through the server with the GitHub connection's token, so the key never
reaches the cloud computer; when the job is done the server pushes its Work branch, refusing any
other branch, a forced push or a change under `.github/`, and opens the job's pull
request with no card (the check was the launch). A pull request outside a coding job keeps its
card, and only a Repository the user picked can be launched on. A new project gets a private
Repository made on the user's GitHub, with no card, and goes on as a picked one; without GitHub's
Administration permission it stays on the cloud computer and the user is told what to grant."""

import json
import re
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api import picked_repository
from tests.api.cloud_computers import name_cloud_computer
from tests.api.picked_repository import commit as _commit
from tests.api.picked_repository import run_git as _git
from tests.api.rpc import Rpc
from tests.api.test_ws_coding_jobs import RELAY, coding_agent, output
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_openai import FakeOpenAI, task_note

type Json = dict[str, Any]

# GitHub connected, with acme/private picked (`tests.api.picked_repository`).
github = picked_repository.github
fake_providers = picked_repository.fake_providers
picked = picked_repository.picked

FIX = "The login page loops back to itself after a correct password. Find the cause and fix it."
LAUNCH: Json = {"action": "launch", "prompt": FIX, "repo": "acme/private", "title": "Fix the login"}


@pytest.fixture(autouse=True)
def named(picked: str) -> None:
    name_cloud_computer()
    with paths.config_file().open("a") as written:
        written.write(f"model_relay: {RELAY}\n")


def _launch(fake_openai: FakeOpenAI, rpc: Rpc, launch: Json = LAUNCH) -> tuple[str, Json]:
    """A chat that launched a coding job: its session and what the launch answered."""
    fake_openai.reply(coding_agent(launch))
    fake_openai.reply("A coding job is on the login fix.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Fix the login loop in acme/private")
    return session, output(fake_openai, "launch")


def test_a_job_works_in_the_picked_repository_with_its_history_and_never_holds_the_key(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    _, launched = _launch(fake_openai, rpc)

    job_id = launched["job_id"]
    [start] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]
    assert start["directory"] == f"~/coding-jobs/{job_id}"
    checkout = fake_cloud_computer.coding_checkout(job_id)
    # The whole history, so git log and git blame work in it.
    assert _git(checkout, "log", "--format=%s", "main").split("\n")[:-1] == [
        "Fix the header",
        "Add the login page",
        "Start the site",
    ]
    assert "summary Fix the header" in _git(checkout, "blame", "--porcelain", "README.md")
    assert _git(checkout, "rev-parse", "--abbrev-ref", "HEAD").strip() == f"atlas/{job_id}"
    # Its commits are the user's on GitHub, and it has no remote to push to with a key.
    assert _git(checkout, "config", "user.name").strip() == "Octocat"
    assert _git(checkout, "config", "user.email").strip() == "42+octocat@users.noreply.github.com"
    assert _git(checkout, "remote").strip() == ""
    assert github.git.services == ["git-upload-pack"]
    sent = json.dumps([r.body for r in fake_cloud_computer.requests])
    assert "server-only-github-token" not in sent
    assert launched["project"] == "acme/private"


def _cards(rpc: Rpc, events: list[Json]) -> list[Json]:
    asked = [e for e in events if e["type"] == "approval.request"]
    return asked + rpc.call("approval.list")["cards"]


SUMMARY = "The session cookie was set after the redirect; it is set first now. Test added."
URL = "https://github.com/acme/private/pull/9"


def test_a_done_jobs_work_branch_lands_on_github_and_its_pull_request_opens_with_no_card(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    session, launched = _launch(fake_openai, rpc, {**LAUNCH, "draft": True})
    job_id = launched["job_id"]
    checkout = fake_cloud_computer.coding_checkout(job_id)
    _commit(checkout, {"login.py": "set_cookie()\nredirect()\n"}, "Set the cookie first")
    tip = _commit(checkout, {"test_login.py": "def test_login(): ...\n"}, "Test the login")

    fake_openai.reply("The login fix is done and its pull request is open.")
    fake_cloud_computer.finish_coding_job(job_id, summary=SUMMARY)
    told = rpc.events_until_complete(session_id=session)

    branch = f"atlas/{job_id}"
    assert github.git.tip(branch) == tip
    assert github.git.log(branch)[:3] == [
        "Test the login",
        "Set the cookie first",
        "Fix the header",
    ]
    assert github.git.log("main")[0] == "Fix the header"
    assert github.pr is not None
    assert (github.pr["head"]["ref"], github.pr["base"]["ref"]) == (branch, "main")
    assert github.pr["title"] == "Fix the login"
    assert SUMMARY in github.pr["body"]
    assert github.pr["body"].endswith(f"Made by Atlas's coding agent (coding job {job_id}).")
    assert github.pr["draft"] is True
    assert f"Pull request: {URL}" in task_note(fake_openai.requests[-1])
    assert _cards(rpc, told) == []
    [record, opened] = rpc.call("trail.list", {"kind": "did"})["records"]
    assert record["detail"] == f"Done · acme/private · {branch} · 2 commits · pull request {URL}"
    assert (opened["id"], opened["went_without_card"]) == (f"coding-pr:{job_id}", True)

    fake_openai.reply(coding_agent({"action": "get", "job_id": job_id}, "get"))
    fake_openai.reply("It's done.")
    rpc.submit(session, "Where is it?")
    assert output(fake_openai, "get")["pr_url"] == URL
    # Read again, nothing is pushed or opened twice.
    assert github.git.services.count("git-receive-pack") == 1
    opened = [r for r in github.requests if r.method == "POST" and r.url.path.endswith("/pulls")]
    assert len(opened) == 1


SHOT = bytes.fromhex("89504e470d0a1a0a") + b"the login page, signed in"
DEMO = b"\x00\x00\x00\x18ftypmp42 the login, recorded"


def test_the_screenshots_and_recording_its_report_names_go_in_its_pull_request(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    session, launched = _launch(fake_openai, rpc)
    job_id = launched["job_id"]
    [start] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]
    assert "atlas-artifacts/" in start["brief"]
    checkout = fake_cloud_computer.coding_checkout(job_id)
    _commit(checkout, {"login.py": "set_cookie()\nredirect()\n"}, "Set the cookie first")
    (checkout / "atlas-artifacts").mkdir()
    (checkout / "atlas-artifacts" / "signed-in.png").write_bytes(SHOT)
    (checkout / "atlas-artifacts" / "login.mp4").write_bytes(DEMO)
    (checkout / "atlas-artifacts" / "draft.png").write_bytes(b"\x89PNG never named")

    fake_openai.reply("Done; the pull request shows it working.")
    said = f"{SUMMARY} Saved atlas-artifacts/signed-in.png and atlas-artifacts/login.mp4."
    fake_cloud_computer.finish_coding_job(job_id, summary=said)
    rpc.events_until_complete(session_id=session)

    # Each is linked in the pull request, served by Atlas, as Cursor's artifacts are by cursor.com.
    assert github.pr is not None
    body = github.pr["body"]
    links = dict(re.findall(r"\[([\w.-]+)\]\((https://atlas\.example\.com/shared/[^)]+)\)", body))
    assert sorted(links) == ["login.mp4", "signed-in.png"]
    assert f"![signed-in.png]({links['signed-in.png']})" in body
    for name, content in (("signed-in.png", SHOT), ("login.mp4", DEMO)):
        served = browser.get(links[name].removeprefix("https://atlas.example.com"))
        assert served.status_code == 200
        assert served.content == content
    assert "draft.png" not in body
    assert body.endswith(f"Made by Atlas's coding agent (coding job {job_id}).")
    # The run is told where they are, to show the user.
    note = task_note(fake_openai.requests[-1])
    assert f"~/coding-jobs/{job_id}/atlas-artifacts/signed-in.png" in note
    assert f"~/coding-jobs/{job_id}/atlas-artifacts/login.mp4" in note
    # The GitHub key still never reached the cloud computer.
    sent = json.dumps([r.body for r in fake_cloud_computer.requests])
    assert "server-only-github-token" not in sent


def _refused(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    session: str,
    job_id: str,
) -> str:
    """Finish the job as its checkout stands; what its run was told."""
    fake_openai.reply("Nothing was pushed.")
    fake_cloud_computer.finish_coding_job(job_id, summary="Done.")
    rpc.events_until_complete(session_id=session)
    return task_note(fake_openai.requests[-1])


def test_work_committed_on_another_branch_is_not_pushed_and_the_run_is_told_why(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    session, launched = _launch(fake_openai, rpc)
    job_id = launched["job_id"]
    checkout = fake_cloud_computer.coding_checkout(job_id)
    _git(checkout, "switch", "-q", "main")
    _commit(checkout, {"login.py": "fixed\n"}, "Fix the login on main")

    told = _refused(fake_openai, rpc, fake_cloud_computer, session, job_id)

    assert (
        f"Nothing was pushed: the coding agent committed on main, not on its Work branch"
        f" atlas/{job_id}" in told
    )
    assert github.git.log("main")[0] == "Fix the header"
    assert github.git.tip(f"atlas/{job_id}") is None
    assert "git-receive-pack" not in github.git.services
    assert github.pr is None
    [record] = rpc.call("trail.list", {"kind": "did"})["records"]
    assert record["detail"].endswith("not pushed")


def test_a_push_that_would_rewrite_github_work_branch_is_refused_never_forced(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    session, launched = _launch(fake_openai, rpc)
    job_id = launched["job_id"]
    branch = f"atlas/{job_id}"
    theirs = github.git.commit(branch, {"notes.md": b"Someone else's\n"}, "Someone else's push")
    _commit(fake_cloud_computer.coding_checkout(job_id), {"login.py": "fixed\n"}, "Fix the login")

    told = _refused(fake_openai, rpc, fake_cloud_computer, session, job_id)

    assert "would rewrite them, and Atlas never force-pushes" in told
    assert github.git.tip(branch) == theirs
    assert github.pr is None


def test_a_change_under_github_workflows_is_refused_with_nothing_pushed(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    session, launched = _launch(fake_openai, rpc)
    job_id = launched["job_id"]
    checkout = fake_cloud_computer.coding_checkout(job_id)
    _commit(checkout, {"login.py": "fixed\n"}, "Fix the login")
    _commit(checkout, {".github/workflows/ci.yml": "on: push\n"}, "Run the tests on every push")

    told = _refused(fake_openai, rpc, fake_cloud_computer, session, job_id)

    assert "1 of the job's commits change .github/" in told
    assert github.git.tip(f"atlas/{job_id}") is None
    assert github.pr is None


@pytest.mark.parametrize(
    "path",
    [".github/actions/setup/action.yml", ".github/dependabot.yml", ".github/CODEOWNERS"],
)
def test_a_change_anywhere_under_github_is_refused_with_nothing_pushed(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
    path: str,
) -> None:
    session, launched = _launch(fake_openai, rpc)
    job_id = launched["job_id"]
    checkout = fake_cloud_computer.coding_checkout(job_id)
    _commit(checkout, {"login.py": "fixed\n", path: "runs: using: composite\n"}, "Fix the login")

    told = _refused(fake_openai, rpc, fake_cloud_computer, session, job_id)

    assert "1 of the job's commits change .github/" in told
    assert github.git.tip(f"atlas/{job_id}") is None
    assert github.pr is None


def test_the_brief_and_the_pull_request_say_its_code_runs_in_the_repositorys_ci(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    session, launched = _launch(fake_openai, rpc)
    job_id = launched["job_id"]
    [start] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]
    assert "never change anything under .github/" in start["brief"]
    assert "runs in the repository's CI" in start["brief"]
    _commit(fake_cloud_computer.coding_checkout(job_id), {"login.py": "fixed\n"}, "Fix the login")

    fake_openai.reply("Its pull request is open.")
    fake_cloud_computer.finish_coding_job(job_id, summary=SUMMARY)
    rpc.events_until_complete(session_id=session)

    assert github.pr is not None
    assert "runs in the repository's CI" in github.pr["body"]


def test_a_pull_request_atlas_opens_itself_still_waits_on_its_card(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    session, launched = _launch(fake_openai, rpc)
    job_id = launched["job_id"]
    _commit(fake_cloud_computer.coding_checkout(job_id), {"login.py": "fixed\n"}, "Fix the login")
    _refused(fake_openai, rpc, fake_cloud_computer, session, job_id)
    github.mcp.answer("create_pull_request", {"number": 10})
    opening = {
        "owner": "acme",
        "repo": "private",
        "title": "Fix the login, again",
        "head": f"atlas/{job_id}",
        "base": "main",
        "body": "Opened by Atlas itself.",
    }

    run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "github", "action": "create_pull_request", "arguments": opening},
    )

    assert github.mcp.tool_calls == []
    [card] = [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"]
    assert card["heading"] == "Allow Atlas to create pull request in GitHub?"


BUILD: Json = {
    "action": "launch",
    "prompt": "Build a one-page site for Acme.",
    "new_repo": True,
    "title": "Acme site",
}


def _made(github: FakeGitHub) -> list[Json]:
    """What each Repository Atlas asked GitHub to make was asked with."""
    asked = [r for r in github.requests if r.method == "POST" and r.url.path == "/user/repos"]
    return [json.loads(r.content) for r in asked]


def _then(fake_openai: FakeOpenAI, rpc: Rpc, session: str, arguments: Json, call_id: str) -> Json:
    """The chat's next turn makes one CodingAgent call; what it answered."""
    fake_openai.reply(coding_agent(arguments, call_id))
    fake_openai.reply("Done.")
    rpc.submit(session, "Go on.")
    return output(fake_openai, call_id)


def _built(fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer) -> Json:
    """A new project launched, its page committed and its run ended: its session and launch."""
    session, launched = _launch(fake_openai, rpc, BUILD)
    checkout = fake_cloud_computer.coding_checkout(launched["job_id"])
    _commit(checkout, {"index.html": "<h1>Acme</h1>\n"}, "Build the page")
    fake_openai.reply("The site is built. Shall I publish it?")
    fake_cloud_computer.finish_coding_job(launched["job_id"], summary="One page, with a header.")
    rpc.events_until_complete(session_id=session)
    return {"session": session, **launched}


PUBLISH: Json = {
    "action": "publish_repository",
    "repo_name": "acme-site",
    "visibility": "private",
    "confirm": True,
}


def test_a_new_project_starts_unpublished_and_is_published_only_on_the_users_answer(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    # Grok Bot's new_repo starts an unpublished draft; creating a repository needs a yes first.
    built = _built(fake_openai, rpc, fake_cloud_computer)
    session, job_id = built["session"], built["job_id"]

    assert _made(github) == []
    assert built["project"] == "a new project on your cloud computer"
    assert "question card" in built["message"] and "publish_repository" in built["message"]
    [start] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]
    assert "not on GitHub" in start["brief"]
    assert github.pr is None

    unasked = _then(fake_openai, rpc, session, {**PUBLISH, "job_id": job_id, "confirm": False}, "a")
    assert "question card" in unasked["error"]
    assert _made(github) == []

    published = _then(fake_openai, rpc, session, {**PUBLISH, "job_id": job_id}, "publish")
    [asked] = _made(github)
    assert (asked["name"], asked["private"], asked["auto_init"]) == ("acme-site", True, False)
    assert job_id in asked["description"]
    assert published["repo"] == "octocat/acme-site"
    assert published["url"] == "https://github.com/octocat/acme-site"
    assert github.made["acme-site"].git.log("main") == ["Build the page"]
    again = _then(fake_openai, rpc, session, {**PUBLISH, "job_id": job_id}, "again")
    assert "published once" in again["error"]
    assert len(_made(github)) == 1

    # Its later runs' work comes as a pull request to the Repository it became.
    fake_openai.reply(
        coding_agent({"action": "reply", "job_id": job_id, "prompt": "Add a footer."})
    )
    fake_openai.reply("Sent it the footer.")
    rpc.submit(session, "Add a footer too.")
    checkout = fake_cloud_computer.coding_checkout(job_id)
    _commit(checkout, {"footer.html": "<footer/>\n"}, "Add the footer")
    fake_openai.reply("The footer's pull request is open.")
    fake_cloud_computer.finish_coding_job(job_id, summary="A footer.")
    rpc.events_until_complete(session_id=session)

    assert github.pr is not None
    assert github.pr["repository"] == "octocat/acme-site"
    assert (github.pr["head"]["ref"], github.pr["base"]["ref"]) == (f"atlas/{job_id}", "main")
    assert github.made["acme-site"].git.log(f"atlas/{job_id}") == [
        "Add the footer",
        "Build the page",
    ]
    sent = json.dumps([r.body for r in fake_cloud_computer.requests])
    assert "server-only-github-token" not in sent


def test_a_new_project_is_published_private_never_public(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    # As Grok Bot's: its choices are only you or your team, never public (its study's
    # skills/managed/source-control/SKILL.md:27); making it public is the user's own step on GitHub.
    built = _built(fake_openai, rpc, fake_cloud_computer)
    session, job_id = built["session"], built["job_id"]
    public = {**PUBLISH, "job_id": job_id, "visibility": "public"}

    refused = _then(fake_openai, rpc, session, public, "public")

    assert "private" in refused["error"]
    assert _made(github) == []
    assert "only its name" in built["message"]


def test_a_name_taken_by_another_repository_is_asked_again_and_nothing_is_pushed(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    github.make("acme-site", "The user's own")
    built = _built(fake_openai, rpc, fake_cloud_computer)

    taken = _then(fake_openai, rpc, built["session"], {**PUBLISH, "job_id": built["job_id"]}, "p")

    assert "is taken" in taken["error"] and "another name" in taken["error"]
    assert github.made["acme-site"].git.log("main") == ["Initial commit"]


def test_without_githubs_administration_permission_publishing_says_what_to_grant(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    github.may_create = False
    built = _built(fake_openai, rpc, fake_cloud_computer)

    refused = _then(fake_openai, rpc, built["session"], {**PUBLISH, "job_id": built["job_id"]}, "p")

    assert "Administration" in refused["error"] and "read and write" in refused["error"]
    assert github.made == {}


@pytest.mark.parametrize("repo", ["acme/other", "~/acme-site", "someone/else"])
def test_only_a_repository_the_user_picked_can_be_launched_on(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
    repo: str,
) -> None:
    _, launched = _launch(fake_openai, rpc, {**LAUNCH, "repo": repo})

    assert f"{repo} isn't one of the Repositories the user picked for Atlas" in launched["error"]
    assert not [r for r in fake_cloud_computer.requests if r.path.startswith("/coding/")]
    assert not [r for r in fake_cloud_computer.requests if r.path == "/files/upload"]
    assert github.git.services == []
