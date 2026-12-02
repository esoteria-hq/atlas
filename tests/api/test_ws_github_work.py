"""Private Git workflows use selected scope, commit digests and an Atlas-owned branch."""

import json
from urllib.parse import parse_qsl, urlsplit

from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.tool_runs import tool_output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def test_private_checkout_publish_pr_update_and_selection_revocation(
    fake_openai: FakeOpenAI,
) -> None:
    github, cloud = FakeGitHub(), FakeCloudComputer()
    name_cloud_computer()
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(),
                providers=Providers(github.provider()),
                cloud_computer=cloud.client(),
                learn_your_voice=False,
            )
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        connection = _connect_github(rpc, client)
        session = rpc.call("session.create")["session_id"]

        def call(
            name: str, args: dict[str, object], *, uncertain: bool = False
        ) -> dict[str, object]:
            return _call(rpc, fake_openai, session, name, args, uncertain=uncertain)

        invalid = call(
            "CloneGitHubRepository",
            {"connection_id": connection, "repository_id": True},
        )
        assert "error" in invalid, invalid
        denied = call(
            "CloneGitHubRepository",
            {"connection_id": connection, "repository_id": 2},
        )
        assert "error" in denied
        checked = call(
            "CloneGitHubRepository",
            {"connection_id": connection, "repository_id": 1},
        )
        assert "checkout_id" in checked, checked
        identity = str(checked["checkout_id"])
        assert all("server-only-github-token" not in str(r.body) for r in cloud.requests)
        path = str(checked["path"])
        cloud.file(path + "/README.md", b"fixed\n")
        pushed = call(
            "PublishGitHubBranch",
            {
                "checkout_id": identity,
                "title": "Fix requested issue",
                "body": "Tested.",
                "message": "Fix",
            },
        )
        assert pushed.get("pull_request") == "https://github.com/acme/private/pull/9", pushed
        cloud.file(path + "/README.md", b"fixed again\n")
        updated = call(
            "PublishGitHubBranch",
            {
                "checkout_id": identity,
                "title": "Fix requested issue",
                "body": "More tests.",
                "message": "Follow-up",
            },
        )
        assert updated["pull_request"] == pushed["pull_request"]
        assert (
            len(
                [r for r in github.requests if r.method == "POST" and r.url.path.endswith("/pulls")]
            )
            == 1
        )
        assert any(r.method == "PATCH" and r.url.path.endswith("/pulls/9") for r in github.requests)
        assert not any(
            r.method == "PATCH" and r.url.path.endswith("/heads/main") for r in github.requests
        )
        cloud.file(path + "/README.md", b"third change\n")
        branch_path = "/repos/acme/private/git/refs/heads/" + str(checked["branch"])
        github.lose_next = ("PATCH", branch_path)
        call("PublishGitHubBranch", {"checkout_id": identity}, uncertain=True)
        writes = len(
            [r for r in github.requests if r.method == "PATCH" and r.url.path == branch_path]
        )
        # The unconfirmed push pauses its task; the user stops it and asks again in the same chat.
        paused = next(
            t["id"]
            for t in rpc.call("task.list", {"session_id": session})["tasks"]
            if t["wait_reason"] == "reconciliation"
        )
        assert rpc.call("task.stop", {"task_id": paused})["accepted"]
        confirmed = call("CheckGitHubWrite", {"checkout_id": identity})
        assert confirmed["confirmed"], confirmed
        assert (
            len([r for r in github.requests if r.method == "PATCH" and r.url.path == branch_path])
            == writes
        )
        other_chat = rpc.call("session.create")["session_id"]
        elsewhere = _call(
            rpc, fake_openai, other_chat, "PublishGitHubBranch", {"checkout_id": identity}
        )
        assert "belongs to" in str(elsewhere["error"])
        rpc.call("github.select", {"connection_id": connection, "repository_ids": []})
        refused = call("PublishGitHubBranch", {"checkout_id": identity})
        assert "selected" in str(refused).lower()


def test_checkout_uses_a_legacy_work_path_on_the_older_cloud_release(
    fake_openai: FakeOpenAI,
) -> None:
    github, cloud = FakeGitHub(), FakeCloudComputer()
    cloud.before_the_home_folder = True
    name_cloud_computer()
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(),
                providers=Providers(github.provider()),
                cloud_computer=cloud.client(),
                learn_your_voice=False,
            )
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        connection = _connect_github(rpc, client)
        checked = _call(
            rpc,
            fake_openai,
            rpc.call("session.create")["session_id"],
            "CloneGitHubRepository",
            {"connection_id": connection, "repository_id": 1},
        )

    assert "error" not in checked, checked
    assert str(checked["path"]).startswith("work/repositories/")
    assert checked["folder"] is None
    assert cloud.content(str(checked["path"]) + "/README.md")


def test_a_push_uploads_only_the_files_that_changed(fake_openai: FakeOpenAI) -> None:
    github, cloud, waits = FakeGitHub(), FakeCloudComputer(), list[float]()
    # More files than GitHub lets Atlas create in a minute, were each uploaded.
    github.files({f"src/module_{n}.py": f"VALUE = {n}\n".encode() for n in range(120)})
    name_cloud_computer()

    async def wait(seconds: float) -> None:
        waits.append(seconds)

    with (
        rep_client(
            create_app(
                openai=fake_openai.client(),
                providers=Providers(github.provider(), wait=wait),
                cloud_computer=cloud.client(),
                learn_your_voice=False,
            )
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        connection = _connect_github(rpc, client)
        session = rpc.call("session.create")["session_id"]
        checked = _call(
            rpc,
            fake_openai,
            session,
            "CloneGitHubRepository",
            {"connection_id": connection, "repository_id": 1},
        )
        cloud.file(str(checked["path"]) + "/src/module_7.py", b"VALUE = 'seven'\n")
        cloud.file(str(checked["path"]) + "/src/new.py", b"VALUE = 'new'\n")
        pushed = _call(
            rpc,
            fake_openai,
            session,
            "PublishGitHubBranch",
            {"checkout_id": checked["checkout_id"], "title": "Seven", "body": "", "message": "7"},
        )

    assert pushed.get("pull_request") == "https://github.com/acme/private/pull/9", pushed
    uploads = [r for r in github.requests if r.url.path.endswith("/git/blobs")]
    assert [r.method for r in uploads] == ["POST", "POST"]
    assert waits == []
    assert github.blobs[github.trees[github.tree][7]["sha"]] == b"VALUE = 'seven'\n"


def test_a_publish_card_shows_which_files_change_never_their_content(
    fake_openai: FakeOpenAI,
) -> None:
    from tests.api.test_ws_approvals import card_of

    github, cloud = FakeGitHub(), FakeCloudComputer()
    github.files({"README.md": b"hello\n", "src/old.py": b"OLD = 1\n"})
    name_cloud_computer()
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(),
                providers=Providers(github.provider()),
                cloud_computer=cloud.client(),
                learn_your_voice=False,
            )
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        connection = _connect_github(rpc, client)
        session = rpc.call("session.create")["session_id"]
        checked = _call(
            rpc,
            fake_openai,
            session,
            "CloneGitHubRepository",
            {"connection_id": connection, "repository_id": 1},
        )
        cloud.file(str(checked["path"]) + "/README.md", b"hello again\n")
        cloud.file(str(checked["path"]) + "/src/new.py", b"NEW = 1\n")
        args = {"checkout_id": checked["checkout_id"], "title": "Greeting", "message": "Greet"}
        fake_openai.reply(ToolCall("PublishGitHubBranch", args, call_id="call-publish"))
        fake_openai.reply("Ready.")
        card = card_of(rpc.submit(session, "Publish it: " + json.dumps(args)))

    lines = {line["label"]: line["value"] for line in card["tool_action"]["lines"]}
    assert lines["Files"] == "README.md (changed)\nsrc/new.py (added)"
    assert lines["Repository"] == "acme/private"
    assert card["yes_word"] == "Allow"
    assert "hello again" not in json.dumps(card)


def _call(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    session: str,
    name: str,
    args: dict[str, object],
    *,
    uncertain: bool = False,
) -> dict[str, object]:
    call_id = "call-" + str(len(fake_openai.requests))
    fake_openai.reply(ToolCall(name, args, call_id=call_id))
    fake_openai.reply("Ready.")
    events = rpc.submit(session, "Perform " + name + " with these arguments: " + json.dumps(args))
    output = tool_output(fake_openai, call_id)
    if "approval_id" in output:
        from tests.api.action_decisions import commit, result

        output = result(commit(fake_openai, rpc, events))
    if uncertain:
        task = next(
            t
            for t in rpc.call("task.list", {"session_id": session})["tasks"]
            if any(s["call_id"] == call_id for s in t["steps"])
        )
        assert task["wait_reason"] == "reconciliation", task
        assert task["steps"][-1]["status"] == "uncertain", task
        return {"uncertain": True}
    return output


def _connect_github(rpc: Rpc, client: TestClient) -> str:
    query = dict(
        parse_qsl(urlsplit(str(rpc.call("connection.start", {"provider": "github"})["url"])).query)
    )
    client.get("/oauth/callback", params={"state": query["state"], "code": "github-code"})
    connection = rpc.call("connection.list")["connections"][-1]["id"]
    rpc.call("github.select", {"connection_id": connection, "repository_ids": [1]})
    return connection


def test_github_publish_permission_uses_the_checkout_account(fake_openai: FakeOpenAI) -> None:
    from atlas.api.app import create_app
    from atlas.integrations.providers import Providers
    from atlas.store.connections import save_connection
    from atlas.store.db import connect
    from tests.api.cloud_computers import name_cloud_computer
    from tests.api.rep_client import rep_client
    from tests.fakes.fake_cloud_computer import FakeCloudComputer
    from tests.fakes.fake_github import FakeGitHub

    github, cloud = FakeGitHub(), FakeCloudComputer()
    name_cloud_computer()
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(),
                providers=Providers(github.provider()),
                cloud_computer=cloud.client(),
                learn_your_voice=False,
            )
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        with connect() as database:
            save_connection(
                database,
                provider="github",
                address="other@example.com",
                name="Other",
                scopes=(),
                now=1,
                key="other",
            )
        selected = _connect_github(rpc, client)
        session = rpc.call("session.create")["session_id"]
        checked = _call(
            rpc,
            fake_openai,
            session,
            "CloneGitHubRepository",
            {"connection_id": selected, "repository_id": 1},
        )
        rpc.call(
            "permission_levels.set",
            {"connection_id": selected, "action": "PublishGitHubBranch", "enabled": False},
        )

        output = _call(
            rpc,
            fake_openai,
            session,
            "PublishGitHubBranch",
            {"checkout_id": checked["checkout_id"]},
        )

        assert "switched" in str(output["error"])
        assert github.pr is None
