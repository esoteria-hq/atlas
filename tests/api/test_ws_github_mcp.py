"""GitHub through GitHub's own MCP server, on the user's one GitHub sign-in: reads of the picked
Repositories run at once, and nothing reaches GitHub for a Repository the user didn't pick, a tool
Atlas never runs, or one its sheet doesn't know (`.scratch/github-mcp/spec.md`)."""

from collections.abc import Generator
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.tool_runs import run_tool
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]

TOOLSETS = "context,repos,git,issues,labels,pull_requests,actions"


@pytest.fixture
def github() -> FakeGitHub:
    return FakeGitHub()


@pytest.fixture
def rpc(fake_openai: FakeOpenAI, github: FakeGitHub) -> Generator[Rpc]:
    """The engine with GitHub connected and acme/private picked (acme/other is not)."""
    app = create_app(
        openai=fake_openai.client(), providers=Providers(github.provider()), learn_your_voice=False
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        url = str(rpc.call("connection.start", {"provider": "github"})["url"])
        state = dict(parse_qsl(urlsplit(url).query))["state"]
        client.get("/oauth/callback", params={"state": state, "code": "github-code"})
        [connection] = rpc.call("connection.list")["connections"]
        rpc.call("github.select", {"connection_id": connection["id"], "repository_ids": [1]})
        yield rpc


def test_a_file_in_a_picked_repository_is_read_at_once_through_githubs_mcp(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    github.mcp.answer("get_file_contents", {"content": "hello\n", "path": "README.md"})

    called = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "github",
            "action": "get_file_contents",
            "arguments": {"owner": "acme", "repo": "private", "path": "README.md"},
        },
    )

    assert called.result["response"] == {"content": "hello\n", "path": "README.md"}
    assert github.mcp.tool_calls == [
        ("get_file_contents", {"owner": "acme", "repo": "private", "path": "README.md"})
    ]
    assert set(github.mcp.toolsets) == {TOOLSETS}
    assert rpc.call("approval.list")["cards"] == []


def read(fake_openai: FakeOpenAI, rpc: Rpc, action: str, arguments: Json) -> Json:
    """What a call of GitHub's `action` with `arguments` gave the model."""
    return run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "github", "action": action, "arguments": arguments},
    ).result


def test_a_repository_the_user_didnt_pick_is_refused_with_nothing_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    result = read(fake_openai, rpc, "list_issues", {"owner": "acme", "repo": "other"})

    assert result["error"].startswith(
        "Not sent: acme/other isn't a Repository the user picked for Atlas (acme/private)."
    )
    assert github.mcp.tool_calls == []


def test_a_search_names_only_picked_repositories_or_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    github.mcp.answer("search_code", {"total_count": 1, "items": [{"path": "login.py"}]})

    everywhere = read(fake_openai, rpc, "search_code", {"query": "signup language:python"})
    outside = read(
        fake_openai, rpc, "search_code", {"query": "signup repo:acme/private repo:acme/other"}
    )
    picked = read(
        fake_openai, rpc, "search_code", {"query": "signup error or warning repo:Acme/Private"}
    )

    assert everywhere["error"] == (
        "GitHub's search_code wasn't sent: name the Repository as owner and repo, or with"
        " repo:owner/name in the query. The user picked: acme/private."
    )
    assert outside["error"].startswith("Not sent: acme/other isn't a Repository the user picked")
    assert picked["response"] == {"total_count": 1, "items": [{"path": "login.py"}]}
    assert github.mcp.tool_calls == [
        ("search_code", {"query": "signup error or warning repo:Acme/Private"})
    ]


@pytest.mark.parametrize(
    "query",
    [
        # Each would search beyond the picked Repository.
        "secret -repo:acme/other",
        "secret repo:acme/private OR org:evil",
        "secret repo:acme/private user:someone",
        "secret repo:acme/private owner:evil",
    ],
)
def test_a_search_that_could_reach_beyond_the_picks_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub, query: str
) -> None:
    result = read(
        fake_openai, rpc, "search_issues", {"query": query, "owner": "acme", "repo": "private"}
    )

    assert result["error"].startswith(f"GitHub's search_issues wasn't sent: {query!r} could reach")
    assert github.mcp.tool_calls == []


@pytest.mark.parametrize(
    ("action", "arguments"),
    [
        ("update_pull_request_branch", {"owner": "acme", "repo": "private", "pullNumber": 3}),
        ("actions_run_trigger", {"method": "run_workflow", "owner": "acme", "repo": "private"}),
        ("delete_repository", {"owner": "acme", "repo": "private"}),
        # Its sub-issue can be any issue the user can reach, picked or not.
        (
            "sub_issue_write",
            {"method": "add", "owner": "acme", "repo": "private", "sub_issue_id": 7},
        ),
        # A tool GitHub added that the sheet doesn't name.
        ("create_gist", {"content": "x"}),
    ],
)
def test_a_tool_atlas_never_runs_or_doesnt_know_is_refused_by_name_with_nothing_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub, action: str, arguments: Json
) -> None:
    result = read(fake_openai, rpc, action, arguments)

    assert result["error"] == (
        f"Atlas never runs GitHub's {action}. Tell the user they can do it in GitHub themselves."
    )
    assert github.mcp.tool_calls == []


def test_search_offers_githubs_reads_but_never_what_atlas_never_runs(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    found = run_tool(
        fake_openai, rpc, "SearchAppActions", {"query": "pull request merge", "app": "github"}
    ).result

    offered = {action["action"] for action in found["actions"]}
    assert "list_pull_requests" in offered
    assert "merge_pull_request" in offered
    assert offered.isdisjoint({"update_pull_request_branch", "create_gist"})


@pytest.mark.parametrize(
    ("action", "arguments"),
    [
        (
            "create_or_update_file",
            {"path": "README.md", "content": "# Acme", "message": "m", "branch": "atlas/title"},
        ),
        ("push_files", {"branch": "atlas/title", "message": "m", "files": [{"path": "a.py"}]}),
        # GitHub's own delete_file, never Atlas's old file delete of that name (now DeleteFile).
        ("delete_file", {"path": "old.py", "message": "m", "branch": "atlas/tidy"}),
    ],
)
def test_atlas_never_writes_a_repositorys_files_and_sends_the_change_to_a_coding_job(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub, action: str, arguments: Json
) -> None:
    """Grok Bot: "There is no inline tool that commits files … any change to repository
    contents, however small, goes through a cloud agent" (source-control SKILL.md, line 13)."""
    result = read(fake_openai, rpc, action, {"owner": "acme", "repo": "private", **arguments})

    assert result["error"] == (
        f"Atlas never runs GitHub's {action}: any change to a Repository's files, however small,"
        " goes through a coding job (CodingAgent launch), which opens its pull request. Hand the"
        " change to one."
    )
    assert github.mcp.tool_calls == []
    assert pending(rpc) == []
    found = run_tool(
        fake_openai, rpc, "SearchAppActions", {"query": "file push commit", "app": "github"}
    ).result
    offered = {each["action"] for each in found["actions"]}
    assert offered.isdisjoint({"create_or_update_file", "push_files", "delete_file"})


def change(fake_openai: FakeOpenAI, rpc: Rpc, action: str, arguments: Json) -> Json:
    """What a call of GitHub's `action` with `arguments` gave the model, in a request the user
    made, so a change Atlas may make without a click runs."""
    return read(fake_openai, rpc, action, arguments)


def pending(rpc: Rpc) -> list[Json]:
    return [card for card in rpc.call("approval.list")["cards"] if card["status"] == "pending"]


def test_an_issue_the_user_asked_for_is_filed_without_a_click(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    github.mcp.answer(
        "issue_write", {"number": 12, "html_url": "https://github.com/acme/private/issues/12"}
    )
    filed = {"method": "create", "owner": "acme", "repo": "private", "title": "Signup fails"}

    result = change(fake_openai, rpc, "issue_write", filed)

    assert github.mcp.tool_calls == [("issue_write", filed)]
    assert result["status"] == "sent"
    assert pending(rpc) == []


def test_a_label_is_never_deleted(fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub) -> None:
    result = change(
        fake_openai,
        rpc,
        "label_write",
        {"method": "delete", "owner": "acme", "repo": "private", "name": "bug"},
    )

    assert result["error"] == "Atlas never runs GitHub's label_write with method delete."
    assert github.mcp.tool_calls == []


@pytest.mark.parametrize("name", ["fix-typo", "main"])
def test_atlas_never_makes_a_branch_but_its_own(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub, name: str
) -> None:
    branch = {"owner": "acme", "repo": "private", "branch": name, "from_branch": "main"}

    result = change(fake_openai, rpc, "create_branch", branch)

    assert result["error"] == (
        f"Not sent: Atlas makes only its own branches, named atlas/<something>, never {name}."
    )
    assert github.mcp.tool_calls == []


def test_a_branch_of_atlass_own_for_a_coding_job_is_made_without_a_click(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    """Grok Bot's one exception: "On GitHub, `create_branch` is the one exception, for giving an
    agent a branch to work on" (source-control SKILL.md, line 13)."""
    branch = {"owner": "acme", "repo": "private", "branch": "atlas/fix-typo", "from_branch": "main"}

    change(fake_openai, rpc, "create_branch", branch)

    assert github.mcp.tool_calls == [("create_branch", branch)]
    assert pending(rpc) == []


OPEN_PR = {
    "owner": "acme",
    "repo": "private",
    "title": "Fix the login page typo",
    "head": "atlas/fix-typo",
    "base": "main",
    "body": "Fixes the typo.",
}


def test_a_pull_request_waits_on_its_card_and_approve_opens_exactly_it(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    github.mcp.answer("create_pull_request", {"number": 9})

    change(fake_openai, rpc, "create_pull_request", OPEN_PR)

    assert github.mcp.tool_calls == []
    [card] = pending(rpc)
    assert card["heading"] == "Allow Atlas to create pull request in GitHub?"
    shown = {line["label"]: line["value"] for line in card["tool_action"]["lines"]}
    words = {"Title": "Fix the login page typo", "Body": "Fixes the typo."}
    assert shown | {"Owner": "acme", "Repo": "private", "Head": "atlas/fix-typo", **words} == shown
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert github.mcp.tool_calls == [("create_pull_request", OPEN_PR)]


@pytest.mark.parametrize(
    ("action", "arguments"),
    [
        ("add_issue_comment", {"issue_number": 4, "body": "Fixed in #9."}),
        ("pull_request_review_write", {"method": "create", "pullNumber": 4, "body": "LGTM"}),
        ("update_pull_request", {"pullNumber": 9, "reviewers": ["akash"]}),
    ],
)
def test_what_other_people_see_waits_on_its_card_though_the_request_covers_it(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub, action: str, arguments: Json
) -> None:
    change(fake_openai, rpc, action, {"owner": "acme", "repo": "private", **arguments})

    assert github.mcp.tool_calls == []
    [card] = pending(rpc)
    assert card["kind"] == "tool.action"


def test_a_pull_request_from_a_branch_that_isnt_atlass_own_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    result = change(fake_openai, rpc, "create_pull_request", {**OPEN_PR, "head": "akash/feature"})

    assert result["error"].startswith("Not sent: Atlas opens pull requests only from its own")
    assert github.mcp.tool_calls == []
    assert pending(rpc) == []


@pytest.mark.parametrize(
    ("author", "waits"),
    [
        ({"login": "octocat", "id": 42}, False),
        # The user renamed their login since connecting: still theirs, by GitHub's id.
        ({"login": "octocat-renamed", "id": 42}, False),
        ({"login": "akash", "id": 77}, True),
        # Someone else took the user's old login.
        ({"login": "octocat", "id": 99}, True),
    ],
)
def test_closing_an_issue_waits_on_its_card_only_when_someone_else_opened_it(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub, author: Json, waits: bool
) -> None:
    github.mcp.answer("issue_read", {"number": 4, "user": author})
    closing = {"method": "update", "owner": "acme", "repo": "private", "issue_number": 4}

    change(fake_openai, rpc, "issue_write", {**closing, "state": "closed"})

    read_author = (
        "issue_read",
        {"method": "get", "owner": "acme", "repo": "private", "issue_number": 4},
    )
    if waits:
        assert github.mcp.tool_calls == [read_author]
        assert len(pending(rpc)) == 1
    else:
        assert github.mcp.tool_calls == [
            read_author,
            ("issue_write", {**closing, "state": "closed"}),
        ]
        assert pending(rpc) == []


def test_search_says_what_other_people_see_waits_on_the_users_click(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    found = run_tool(
        fake_openai, rpc, "SearchAppActions", {"query": "create pull request", "app": "github"}
    ).result

    runs = {action["action"]: action["runs"] for action in found["actions"]}
    assert runs["create_pull_request"] == "waits for the user's click on its exact card"
    assert runs["list_pull_requests"] == "at once"


def test_a_token_github_refuses_is_refreshed_and_the_read_tried_again(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    github.mcp.answer("list_issues", {"issues": [{"number": 4}]})
    github.mcp.refuse_next(1)

    result = read(fake_openai, rpc, "list_issues", {"owner": "acme", "repo": "private"})

    assert result["response"] == {"issues": [{"number": 4}]}
    refreshes = [
        r
        for r in github.requests
        if r.url.path == "/login/oauth/access_token" and b"grant_type=refresh_token" in r.content
    ]
    assert len(refreshes) == 1


def test_a_change_github_couldnt_be_checked_for_says_nothing_was_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    filed = {"method": "create", "owner": "acme", "repo": "private", "title": "Signup fails"}
    github.fail_next(1)

    result = change(fake_openai, rpc, "issue_write", filed)

    assert result["error"].startswith("Nothing was sent:")
    assert "uncertain" not in result
    assert github.mcp.tool_calls == []


def test_a_read_checks_the_picks_once(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    before = len(github.requests)

    read(fake_openai, rpc, "list_issues", {"owner": "acme", "repo": "private"})

    listings = [r for r in github.requests[before:] if r.url.path == "/user/installations"]
    assert len(listings) == 1
