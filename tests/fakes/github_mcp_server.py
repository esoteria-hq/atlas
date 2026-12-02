"""GitHub's hosted MCP server (`https://api.githubcopilot.com/mcp/`), scripted for `FakeGitHub`,
which hands it every request to that host.

It answers as GitHub's server does (github/github-mcp-server v2.0.3, 2026-10-21): Streamable HTTP,
JSON-RPC 2.0, `initialize` (answering an `Mcp-Session-Id`), `notifications/initialized`,
`tools/list` and `tools/call`, for the bearer of a user token GitHub gave (`good_tokens`), else
HTTP 401. `refuse_next(n)` refuses the next `n` requests' tokens, as GitHub does a token that has
run out. Its tools are GitHub's, by name, with the arguments GitHub's README lists for them
(`TOOLS`), the toolsets each request names recorded in `toolsets`. A tool answers what the test
scripted (`answer(tool, result)`, JSON or made from the call's arguments), else `{}`, as a text
block of JSON. `tool_calls` records each call.
"""

import itertools
import json
from collections.abc import Callable
from typing import Any

import httpx

type Json = dict[str, Any]

URL = "https://api.githubcopilot.com/mcp/"


def _schema(*required: str, **optional: str) -> Json:
    properties = {name: {"type": "string"} for name in required}
    properties |= {name: {"type": kind} for name, kind in optional.items()}
    return {"type": "object", "properties": properties, "required": list(required)}


_REPO = ("owner", "repo")
# Each tool of the toolsets Atlas asks for, and a few of others', with what it takes.
TOOLS: dict[str, Json] = {
    "get_me": _schema(),
    "get_file_contents": _schema(*_REPO, path="string", ref="string"),
    "get_repository_tree": _schema(*_REPO, tree_sha="string"),
    "search_code": _schema("query"),
    "search_commits": _schema("query"),
    "search_repositories": _schema("query"),
    "list_commits": _schema(*_REPO, sha="string"),
    "get_commit": _schema(*_REPO, "sha"),
    "list_branches": _schema(*_REPO),
    "list_tags": _schema(*_REPO),
    "list_releases": _schema(*_REPO),
    "issue_read": _schema("method", *_REPO, issue_number="number"),
    "list_issues": _schema(*_REPO, state="string"),
    "search_issues": _schema("query", owner="string", repo="string"),
    "list_issue_types": _schema("owner"),
    "get_label": _schema(*_REPO, "name"),
    "list_label": _schema(*_REPO),
    "pull_request_read": _schema("method", *_REPO, pullNumber="number"),
    "list_pull_requests": _schema(*_REPO, state="string"),
    "search_pull_requests": _schema("query", owner="string", repo="string"),
    "actions_get": _schema("method", *_REPO, resource_id="string"),
    "actions_list": _schema("method", *_REPO),
    "get_job_logs": _schema(*_REPO, job_id="number", run_id="number", failed_only="boolean"),
    "issue_write": _schema(
        "method", *_REPO, issue_number="number", title="string", body="string", state="string"
    ),
    "label_write": _schema("method", *_REPO, "name", new_name="string", color="string"),
    "sub_issue_write": _schema("method", *_REPO, issue_number="number", sub_issue_id="number"),
    "create_branch": _schema(*_REPO, "branch", from_branch="string"),
    "create_or_update_file": _schema(*_REPO, "path", "content", "message", "branch", sha="string"),
    "push_files": _schema(*_REPO, "branch", "message", files="array"),
    "delete_file": _schema(*_REPO, "path", "message", "branch"),
    "create_pull_request": _schema(*_REPO, "title", "head", "base", body="string"),
    "update_pull_request": _schema(
        *_REPO, pullNumber="number", title="string", state="string", reviewers="array"
    ),
    "add_issue_comment": _schema(*_REPO, "body", issue_number="number"),
    "pull_request_review_write": _schema("method", *_REPO, pullNumber="number", body="string"),
    "merge_pull_request": _schema(*_REPO, pullNumber="number"),
    "update_pull_request_branch": _schema(*_REPO, pullNumber="number"),
    "fork_repository": _schema(*_REPO),
    "create_repository": _schema("name"),
    "delete_repository": _schema(*_REPO),
    "actions_run_trigger": _schema("method", *_REPO),
    "get_teams": _schema(),
    # A tool GitHub added that Atlas's sheet doesn't know.
    "create_gist": _schema("content"),
}


class GitHubMcpServer:
    def __init__(self, good_tokens: Callable[[], set[str]]) -> None:
        self._good_tokens = good_tokens
        self._sessions: set[str] = set()
        self._ids = itertools.count(1)
        self._answers: dict[str, Json | Callable[[Json], Json]] = {}
        self._refusals = 0
        self.toolsets: list[str | None] = []
        self.tool_calls: list[tuple[str, Json]] = []

    def answer(self, tool: str, result: Json | Callable[[Json], Json]) -> None:
        self._answers[tool] = result

    def refuse_next(self, requests: int) -> None:
        self._refusals = requests

    def handle(self, request: httpx.Request) -> httpx.Response:
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if self._refusals:
            self._refusals -= 1
            return httpx.Response(401, json={"message": "Bad credentials"})
        if token not in self._good_tokens():
            return httpx.Response(401, json={"message": "Bad credentials"})
        self.toolsets.append(request.headers.get("x-mcp-toolsets"))
        body: Json = json.loads(request.content)
        method = body.get("method")
        if method == "initialize":
            session = f"session-{next(self._ids)}"
            self._sessions.add(session)
            result: Json = {
                "protocolVersion": body["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "github-mcp-server", "version": "2.0.3"},
            }
            return _rpc(body["id"], result, {"Mcp-Session-Id": session})
        if request.headers.get("mcp-session-id") not in self._sessions:
            return httpx.Response(400, json={"error": "No valid session"})
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "tools/list":
            listed = [
                {"name": name, "description": f"GitHub's {name}", "inputSchema": schema}
                for name, schema in TOOLS.items()
            ]
            return _rpc(body["id"], {"tools": listed})
        name = str(body["params"]["name"])
        arguments: Json = dict(body["params"].get("arguments") or {})
        self.tool_calls.append((name, arguments))
        given = self._answers.get(name, {})
        answer = given(arguments) if callable(given) else given
        return _rpc(body["id"], {"content": [{"type": "text", "text": json.dumps(answer)}]})


def _rpc(id_: object, result: Json, headers: dict[str, str] | None = None) -> httpx.Response:
    message = {"jsonrpc": "2.0", "id": id_, "result": result}
    return httpx.Response(200, json=message, headers=headers or {})
