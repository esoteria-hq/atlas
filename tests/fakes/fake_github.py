"""GitHub App authorization and repository API scripted at the real HTTP boundary.

`fake.over_limit(times, ...)` answers the next `times` API requests as GitHub answers one over a
rate limit (docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api): 403 or 429,
with `x-ratelimit-remaining: 0` and `x-ratelimit-reset` (UTC epoch seconds, on the fake's clock)
for the primary limit, or a secondary limit's message with `retry-after` when given. As GitHub
does, more than 80 content-generating requests (any but GET) in a minute on the fake's clock are
refused as over a secondary limit (`fake.created` holds when each came), and a tree naming a blob
the repository doesn't hold is refused. `fake.files({...})` sets the default branch's files.
`fake.fail_next(times)` fails the next API requests on GitHub's side (502),
`fake.workflows` are acme/private's Actions workflows, `fake.pulls` its pull requests GitHub reads
back by number, `fake.check_runs` each commit's check runs and `fake.statuses` its commit
statuses (the latest of each context, as GitHub's combined status lists them), by its sha.
`fake.mcp` is GitHub's hosted MCP server (`tests/fakes/github_mcp_server.py`), taking the user
token GitHub's sign-in gives, and `fake.git` acme/private's git over smart HTTP
(`tests/fakes/fake_github_git.py`), made when first asked. `fake.pr` is the pull request opened
last, with what it was opened with.

`POST /user/repos` makes a Repository on the user's account, as GitHub does for a GitHub App's
user token with the Administration permission: the App's installation gets it too, so it is
listed with acme/private, read at `/repos/<full name>` and served over git (`fake.made`, by name,
each with its `git`). `fake.make(name)` makes one as if the user had; a name already made is
refused (422), and with `fake.may_create` False every one is refused as GitHub refuses an App
without the permission (403, "Resource not accessible by integration").

A token of the user's own (`fake.personal_token()`, or the one Esoteria's OAuth app gets through
the device flow) says whose it is at `/user`, lists the user's repositories at `GET /user/repos`
and is refused at `/user/installations`, which takes only a GitHub App's token (403); any other
token `/user` doesn't know is 401. The device flow: `POST /login/device/code` answers a device
code, the user code `fake.user_code` and `https://github.com/login/device`, and each poll of
`POST /login/oauth/access_token` with the device code takes the next of `fake.device_answers`: an
error GitHub answers while it waits (`authorization_pending`, `slow_down`, `expired_token`,
`access_denied`), or `"token"` for a token that never expires and has no refresh token. Every
device request is in `fake.device_requests`, with its form.
"""

import base64
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl

import httpx

from atlas.integrations.git_objects import object_sha, tree_sha
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider
from tests.fakes.fake_github_git import GitHubGit
from tests.fakes.github_mcp_server import GitHubMcpServer

# GitHub's limit on content-generating requests a minute.
_CREATING_A_MINUTE = 80
_SECONDARY = (
    "You have exceeded a secondary rate limit. Please wait a few minutes before you try again."
)


@dataclass(frozen=True)
class MadeRepository:
    """A Repository made on the user's account: GitHub's answer for it, and its git."""

    itself: dict[str, Any]
    git: GitHubGit


class FakeGitHub(httpx.AsyncBaseTransport):
    def __init__(self, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.clock = clock
        self.requests: list[httpx.Request] = []
        self._limited: list[httpx.Response] = []
        self.login = "octocat"
        self.answers: dict[tuple[str, str], Any] = {}
        self.blobs: dict[str, bytes] = {}
        self.trees: dict[str, list[dict[str, Any]]] = {}
        # When each content-generating request came, on the fake's clock.
        self.created: list[datetime] = []
        self.files({"README.md": b"hello\n"})
        self.refs = {"main": "c" * 40}
        self.pr: dict[str, Any] | None = None
        self.commits = 0
        self.lose_next: tuple[str, str] | None = None
        # acme/private's GitHub Actions workflows, as GitHub lists them.
        self.workflows: list[dict[str, Any]] = []
        # acme/private's pull requests by number, and each commit's check runs by its sha.
        self.pulls: dict[int, dict[str, Any]] = {}
        self.check_runs: dict[str, list[dict[str, Any]]] = {}
        self.statuses: dict[str, list[dict[str, Any]]] = {}
        self._git: GitHubGit | None = None
        self.made: dict[str, MadeRepository] = {}
        self.may_create = True
        self.user_tokens: set[str] = set()
        self.mcp = GitHubMcpServer(lambda: {"server-only-github-token", *self.user_tokens})
        self.user_code = "WDJB-MJHT"
        self.device_answers: list[str] = ["authorization_pending", "token"]
        self.device_requests: list[dict[str, str]] = []

    def personal_token(self) -> str:
        """A fine-grained personal access token the user made on GitHub."""
        token = f"github_pat_11AAAAAAA0{len(self.user_tokens)}_{'x' * 59}"
        self.user_tokens.add(token)
        return token

    def _device(self, path: str, form: dict[str, str]) -> httpx.Response | None:
        """GitHub's device flow, for Esoteria's OAuth app; None for any other request."""
        if path == "/login/device/code":
            self.device_requests.append(form)
            return httpx.Response(
                200,
                json={
                    "device_code": "device-code-1",
                    "user_code": self.user_code,
                    "verification_uri": "https://github.com/login/device",
                    "expires_in": 900,
                    "interval": 5,
                },
            )
        if path != "/login/oauth/access_token" or "device_code" not in form:
            return None
        self.device_requests.append(form)
        said = self.device_answers.pop(0) if self.device_answers else "expired_token"
        if said != "token":
            return httpx.Response(200, json={"error": said, "interval": 10})
        token = f"gho_device{len(self.user_tokens)}"
        self.user_tokens.add(token)
        return httpx.Response(
            200, json={"access_token": token, "token_type": "bearer", "scope": "repo,read:org"}
        )

    def _repositories(self) -> list[dict[str, Any]]:
        return [
            {"id": 1, "full_name": "acme/private", "private": True, "default_branch": "main"},
            {"id": 2, "full_name": "acme/other", "private": True, "default_branch": "main"},
            *(made.itself for made in self.made.values()),
        ]

    def make(self, name: str, description: str = "", *, started: bool = True) -> "MadeRepository":
        """A Repository `name` on the user's account, with GitHub's first commit when `started`."""
        full_name = f"{self.login}/{name}"
        made = MadeRepository(
            {
                "id": 100 + len(self.made),
                "full_name": full_name,
                "private": True,
                "default_branch": "main",
                "description": description or None,
                "html_url": f"https://github.com/{full_name}",
            },
            GitHubGit(f"/{full_name}.git", ("Initial commit",) if started else ()),
        )
        self.made[name] = made
        return made

    def _create(self, body: dict[str, Any]) -> httpx.Response:
        if not self.may_create:
            return httpx.Response(403, json={"message": "Resource not accessible by integration"})
        if body["name"] in self.made:
            taken = {"field": "name", "message": "name already exists on this account"}
            return httpx.Response(
                422, json={"message": "Repository creation failed.", "errors": [taken]}
            )
        made = self.make(
            body["name"], body.get("description", ""), started=bool(body.get("auto_init"))
        )
        return httpx.Response(201, json={**made.itself, "private": bool(body.get("private"))})

    @property
    def git(self) -> GitHubGit:
        if self._git is None:
            self._git = GitHubGit()
        return self._git

    def provider(self) -> Provider:
        return Provider(
            OAuthApp(
                "github",
                "GitHub",
                "github-id",
                "github-secret",
                "https://github.com/login/oauth/authorize",
                "https://github.com/login/oauth/access_token",
                ("offline_access",),
            ),
            httpx.AsyncClient(transport=self),
        )

    def files(self, files: dict[str, bytes]) -> None:
        """The default branch's files, by path."""
        for content in files.values():
            self.blobs[object_sha("blob", content)] = content
        self._grow(
            [
                {"path": path, "mode": "100644", "sha": object_sha("blob", content)}
                for path, content in files.items()
            ]
        )

    def _grow(self, tree: list[dict[str, Any]]) -> str:
        """Keep `tree` (path, mode, sha) as the latest tree; its sha."""
        self.entries = [
            {**entry, "content": base64.b64encode(self.blobs[entry["sha"]]).decode()}
            for entry in tree
        ]
        self.tree = tree_sha(self.entries)
        self.trees[self.tree] = self.entries
        return self.tree

    def over_limit(
        self,
        times: int,
        *,
        status: int = 403,
        reset_in: int | None = None,
        retry_after: int | None = None,
    ) -> None:
        """The next `times` API requests are refused as over the primary limit, reset in
        `reset_in` seconds, or else over a secondary limit (with `retry-after` when given)."""
        reset = int(self.clock().timestamp()) + (reset_in or 3600)
        headers = {
            "x-ratelimit-limit": "5000",
            "x-ratelimit-remaining": "0" if reset_in is not None else "4990",
            "x-ratelimit-reset": str(reset),
        }
        if retry_after is not None:
            headers["retry-after"] = str(retry_after)
        message = "API rate limit exceeded for user ID 42." if reset_in is not None else _SECONDARY
        body = {"message": message, "documentation_url": "https://docs.github.com/rest"}
        self._limited += [httpx.Response(status, json=body, headers=headers)] * times

    def fail_next(self, times: int, status: int = 502) -> None:
        """The next `times` API requests fail on GitHub's side with `status`."""
        self._limited += [httpx.Response(status, json={"message": "Server Error"})] * times

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await request.aread()
        self.requests.append(request)
        path = request.url.path
        if request.url.host == "api.githubcopilot.com":
            return self.mcp.handle(request)
        if request.url.host == "github.com":
            for served in (self.git, *(made.git for made in self.made.values())):
                if (git := served.answer(request)) is not None:
                    return git
        if self._limited and request.url.host == "api.github.com":
            return self._limited.pop(0)
        if request.method != "GET" and path.startswith("/repos/"):
            now = self.clock()
            self.created = [at for at in self.created if now - at < timedelta(minutes=1)]
            if len(self.created) >= _CREATING_A_MINUTE:
                return httpx.Response(403, json={"message": _SECONDARY})
            self.created.append(now)
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if request.url.host == "github.com" and request.method == "POST":
            device = self._device(path, dict(parse_qsl(request.content.decode())))
            if device is not None:
                return device
        if path.startswith("/user/installations") and token in self.user_tokens:
            return httpx.Response(
                403,
                json={
                    "message": "You must authenticate with an access token authorized to a"
                    " GitHub App in order to list installations"
                },
            )
        if path == "/user/repos" and request.method == "GET":
            return httpx.Response(200, json=self._repositories())
        if path == "/login/oauth/access_token":
            form = dict(parse_qsl(request.content.decode()))
            return httpx.Response(
                200,
                json={
                    "access_token": "server-only-github-token",
                    "refresh_token": "github-refresh",
                    "expires_in": 28800,
                    "scope": "",
                }
                if form.get("code") == "github-code" or form.get("refresh_token")
                else {
                    "error": "bad_verification_code",
                },
            )
        if path == "/user":
            if token != "server-only-github-token" and token not in self.user_tokens:
                return httpx.Response(401, json={"message": "Bad credentials"})
            return httpx.Response(200, json={"id": 42, "login": self.login, "name": "Octocat"})
        if path == "/user/installations":
            return httpx.Response(200, json={"installations": [{"id": 7}], "total_count": 1})
        if path == "/user/installations/7/repositories":
            return httpx.Response(
                200,
                json={
                    "repositories": self._repositories(),
                    "total_count": 2 + len(self.made),
                },
            )
        if path == "/user/repos" and request.method == "POST":
            return self._create(json.loads(request.content))
        for made in self.made.values():
            prefix = f"/repos/{made.itself['full_name']}"
            if path == prefix:
                return httpx.Response(200, json=made.itself)
            if path.startswith(prefix + "/"):
                answer = self.repository(request, prefix)
                return httpx.Response(
                    404 if answer is None else 200,
                    json=answer if answer is not None else {"message": "Not Found"},
                )
        if request.method == "DELETE":
            return httpx.Response(204)
        if path.startswith("/repos/acme/private"):
            answer = self.repository(request)
            if self.lose_next == (request.method, path):
                self.lose_next = None
                raise httpx.ReadTimeout("answer lost", request=request)
            return httpx.Response(
                404 if answer is None else 200,
                json=answer if answer is not None else {"message": "Not Found"},
            )
        answer = self.answers.get((request.method, path))
        if answer is not None:
            if callable(answer):
                answer = answer(json.loads(request.content or b"{}"))
            return httpx.Response(200, json=answer)
        return httpx.Response(404, json={"message": "Not Found"})

    def repository(self, request: httpx.Request, prefix: str = "/repos/acme/private") -> Any:
        selected = self.answers.get((request.method, request.url.path))
        if selected is not None:
            return selected
        path = request.url.path.removeprefix(prefix)
        body = json.loads(request.content or b"{}")
        if not path:
            return {"id": 1, "full_name": "acme/private", "default_branch": "main"}
        if path == "/actions/workflows":
            return {"total_count": len(self.workflows), "workflows": self.workflows}
        number = path.removeprefix("/pulls/")
        if request.method == "GET" and number.isdigit() and int(number) in self.pulls:
            return self.pulls[int(number)]
        if path.startswith("/commits/") and path.endswith("/check-runs"):
            runs = self.check_runs.get(path.split("/")[2], [])
            return {"total_count": len(runs), "check_runs": runs}
        if path.startswith("/commits/") and path.endswith("/status"):
            statuses = self.statuses.get(path.split("/")[2], [])
            combined = _combined(statuses)
            return {"state": combined, "total_count": len(statuses), "statuses": statuses}
        if path.startswith("/git/ref/heads/"):
            sha = self.refs.get(path.removeprefix("/git/ref/heads/"))
            return {"object": {"sha": sha}} if sha else None
        if path == "/git/refs":
            self.refs[body["ref"].removeprefix("refs/heads/")] = body["sha"]
            return {"object": {"sha": body["sha"]}}
        if path.startswith("/git/refs/heads/"):
            self.refs[path.removeprefix("/git/refs/heads/")] = body["sha"]
            return {"object": {"sha": body["sha"]}}
        if path.startswith("/git/commits/"):
            return {"tree": {"sha": self.tree}}
        if path == "/git/commits":
            self.commits += 1
            return {"sha": f"{self.commits:040x}"}
        if path.startswith("/git/trees/"):
            sha = path.removeprefix("/git/trees/")
            if sha not in self.trees:
                return None
            return {
                "sha": sha,
                "truncated": False,
                "tree": [
                    {**entry, "type": "blob", "size": len(self.blobs[entry["sha"]])}
                    for entry in self.trees[sha]
                ],
            }
        if path == "/git/trees":
            if any(entry["sha"] not in self.blobs for entry in body["tree"]):
                return None
            return {"sha": self._grow(body["tree"])}
        if path.startswith("/git/blobs/"):
            return {
                "encoding": "base64",
                "content": base64.b64encode(self.blobs[path.split("/")[-1]]).decode(),
            }
        if path == "/git/blobs":
            content = base64.b64decode(body["content"])
            sha = object_sha("blob", content)
            self.blobs[sha] = content
            return {"sha": sha}
        if path == "/pulls" and request.method == "GET":
            return [self.pr] if self.pr else []
        if path == "/pulls":
            self.pr = {
                "repository": prefix.removeprefix("/repos/"),
                "number": 9,
                "head": {"ref": body["head"]},
                "base": {"ref": body["base"]},
                "title": body["title"],
                "body": body["body"],
                "draft": body.get("draft", False),
            }
            return self.pr
        if path == "/pulls/9" and self.pr:
            self.pr.update(body)
            return self.pr
        return None


def _combined(statuses: list[dict[str, Any]]) -> str:
    """GitHub's combined state: failure for any error or failure, pending for any pending or
    none at all, else success."""
    states = {each["state"] for each in statuses}
    if states & {"error", "failure"}:
        return "failure"
    return "pending" if not statuses or "pending" in states else "success"
