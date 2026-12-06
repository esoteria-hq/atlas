"""Linear, GitHub, Figma and Notion connected by a key the user pastes in place of a sign-in, on an
Atlas with no client of Esoteria's for them (a self-hosted one): each tile offers the key beside
the sign-in with where to make it; a good key connects the account a sign-in would and a tool
reaches it, the key carried as the vendor takes it (Linear's alone, Figma's in its own header);
a bad key is refused in plain words and nothing is kept, and anything that isn't the vendor's key
is refused before it is sent. Pipedrive's is in `tests/tools/test_pipedrive_key.py`."""

import base64
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.figma import figma_app
from atlas.integrations.github import github_app
from atlas.integrations.linear import linear_app
from atlas.integrations.notion import notion_app
from atlas.integrations.providers import Provider, Providers
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_chat import run_tool
from tests.api.test_ws_figma import Figma
from tests.api.test_ws_linear import Linear
from tests.api.test_ws_notion import Notion
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_openai import FakeOpenAI

LINEAR_KEY = "lin_api_" + "a" * 40
FIGMA_TOKEN = "figd_" + "b" * 40
NOTION_SECRET = "ntn_" + "c" * 46
_REFUSED = httpx.Response(401, json={"errors": [{"message": "Authentication required"}]})


def _taking(header: str, value: str, answer: Callable[[httpx.Request], httpx.Response]):
    """A vendor answering only requests that carry `value` in `header`, as its docs name the way
    a key goes; any other is refused 401."""

    def answered(request: httpx.Request) -> httpx.Response:
        if request.headers.get(header) != value:
            return _REFUSED
        return answer(request)

    return answered


class _Notion(Notion):
    """Notion with an internal integration in Acme's workspace, asked who it is at `users/me`."""

    def answer(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/users/me":
            self.requests.append(request)
            bot = {"owner": {"type": "workspace", "workspace": True}, "workspace_name": "Acme"}
            return httpx.Response(
                200,
                json={
                    "object": "user",
                    "id": "bot-atlas",
                    "type": "bot",
                    "name": "Atlas",
                    "bot": {**bot, "workspace_id": "workspace-one"},
                },
            )
        return super().answer(request)


@pytest.fixture
def vendors() -> dict[str, Any]:
    return {"linear": Linear(), "figma": Figma(), "notion": _Notion(), "github": FakeGitHub()}


@pytest.fixture
def engine(fake_openai: FakeOpenAI, vendors: dict[str, Any]) -> Iterator[tuple[TestClient, Rpc]]:
    """A self-hosted Atlas: each of the four set up for its key alone, as the key file leaves it
    with no client of Esoteria's."""
    linear, figma, notion = vendors["linear"], vendors["figma"], vendors["notion"]

    def http(answer: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(answer))

    providers = Providers(
        Provider(linear_app("", ""), http(_taking("authorization", LINEAR_KEY, linear.answer))),
        Provider(figma_app("", ""), http(_taking("x-figma-token", FIGMA_TOKEN, figma.answer))),
        Provider(
            notion_app("", ""),
            http(_taking("authorization", f"Bearer {NOTION_SECRET}", notion.answer)),
        ),
        Provider(github_app("", ""), httpx.AsyncClient(transport=vendors["github"])),
    )
    app = create_app(openai=fake_openai.client(), providers=providers, learn_your_voice=False)
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        yield client, Rpc(socket)


def _add_key(rpc: Rpc, connector: str, key: str) -> dict[str, Any]:
    return rpc.call("connection.add_key", {"connector": connector, "key": key, "settings": {}})


def _tile(rpc: Rpc, connector: str) -> dict[str, Any]:
    return next(c for c in rpc.call("connector.list")["connectors"] if c["id"] == connector)


@pytest.mark.parametrize(
    ("connector", "connects_by"),
    [
        ("linear", "sign_in_or_key"),
        ("figma", "sign_in_or_key"),
        ("notion", "sign_in_or_key"),
        # Nothing here signs in to GitHub, which offers no own app: its key alone connects it.
        ("github", "key"),
    ],
)
def test_each_offers_a_key_with_where_to_make_it(
    engine: tuple[TestClient, Rpc], connector: str, connects_by: str
) -> None:
    _, rpc = engine

    tile = _tile(rpc, connector)

    assert (tile["connects_by"], tile["offered"]) == (connects_by, True)
    assert tile["key_help"]["words"] and tile["key_help"]["link"].startswith("https://")


def test_notions_key_help_says_its_pages_must_be_shared_with_the_integration(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine

    assert "pages you share with it" in _tile(rpc, "notion")["key_help"]["words"]


def test_a_linear_key_connects_the_organization_and_goes_alone_with_no_bearer(
    engine: tuple[TestClient, Rpc], vendors: dict[str, Any], fake_openai: FakeOpenAI
) -> None:
    _, rpc = engine
    linear: Linear = vendors["linear"]

    added = _add_key(rpc, "linear", LINEAR_KEY)
    connection = added["connection"]
    result = run_tool(
        fake_openai,
        rpc,
        "ReadLinearIssue",
        {"connection": connection["id"], "issue": "ENG-42"},
    )

    assert added["refused"] is None
    assert connection["workspace"] == {"id": "org-one", "name": "Acme", "address": "acme"}
    assert connection["products"] == ["Linear"]
    assert result["issue"]["title"] == "Pilot"
    assert linear.requests[-1].headers["authorization"] == LINEAR_KEY


def test_a_wrong_linear_key_is_refused_in_plain_words_and_nothing_is_kept(
    engine: tuple[TestClient, Rpc], isolated_home: Path
) -> None:
    _, rpc = engine

    added = _add_key(rpc, "linear", "lin_api_" + "z" * 40)

    assert added == {
        "connection": None,
        "refused": "Linear didn't take that key. Make a new personal API key and paste it here.",
        "guesses": {},
        "setup": None,
    }
    assert rpc.call("connection.list")["connections"] == []
    assert list((isolated_home / "credentials").glob("*.json")) == []


def test_a_key_pasted_over_a_sign_in_another_vault_key_sealed_is_refused_and_keeps_it(
    engine: tuple[TestClient, Rpc], isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, rpc = engine
    connection = _add_key(rpc, "linear", LINEAR_KEY)["connection"]
    kept = isolated_home / "credentials" / f"{connection['id']}.json"
    sealed = kept.read_bytes()
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(32)).decode())

    added = _add_key(rpc, "linear", LINEAR_KEY)

    assert added["connection"] is None
    assert added["refused"] == (
        "Atlas can't open a sign-in it kept: it was sealed with a Vault key this Atlas doesn't"
        " have. Put your old Vault key back, or disconnect that app on Connectors and connect it"
        " again."
    )
    assert kept.read_bytes() == sealed


def test_what_isnt_a_linear_key_is_refused_before_anything_reaches_linear(
    engine: tuple[TestClient, Rpc], vendors: dict[str, Any]
) -> None:
    _, rpc = engine

    added = _add_key(rpc, "linear", "the client secret")

    assert added["refused"] == "That isn't a Linear key: a Linear key starts with lin_api_."
    assert vendors["linear"].requests == []


def test_a_github_token_connects_and_lists_the_users_own_repositories(
    engine: tuple[TestClient, Rpc], vendors: dict[str, Any]
) -> None:
    _, rpc = engine
    github: FakeGitHub = vendors["github"]

    connection = _add_key(rpc, "github", github.personal_token())["connection"]
    listed = rpc.call("github.repositories", {"connection_id": connection["id"]})

    assert (connection["address"], connection["name"]) == ("octocat", "Octocat")
    assert [r["full_name"] for r in listed["repositories"]] == ["acme/private", "acme/other"]
    assert not any(r.url.path.startswith("/user/installations") for r in github.requests)


def test_a_github_token_github_doesnt_know_is_refused_and_nothing_is_kept(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine

    added = _add_key(rpc, "github", "github_pat_" + "0" * 70)

    assert added["refused"] == (
        "GitHub didn't take that token. Make a new personal access token and paste it here."
    )
    assert rpc.call("connection.list")["connections"] == []


def test_a_figma_token_connects_and_goes_in_figmas_own_header(
    engine: tuple[TestClient, Rpc], vendors: dict[str, Any], fake_openai: FakeOpenAI
) -> None:
    _, rpc = engine
    figma: Figma = vendors["figma"]

    connection = _add_key(rpc, "figma", FIGMA_TOKEN)["connection"]
    result = run_tool(
        fake_openai,
        rpc,
        "ReadFigmaFile",
        {
            "connection": connection["id"],
            "file": "https://www.figma.com/design/AbC123/pilot?node-id=1-2",
        },
    )

    assert (connection["address"], connection["products"]) == ("priya@acme.com", ["Figma"])
    assert result["nodes"]["1:2"]["document"]["name"] == "Checkout"
    sent = figma.requests[-1]
    assert (sent.headers["x-figma-token"], "authorization" in sent.headers) == (FIGMA_TOKEN, False)


def test_a_wrong_figma_token_is_refused_and_nothing_is_kept(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine

    added = _add_key(rpc, "figma", "figd_" + "y" * 40)

    assert added["refused"] == (
        "Figma didn't take that token. Make a new personal access token and paste it here."
    )
    assert rpc.call("connection.list")["connections"] == []


def test_a_notion_secret_connects_its_workspace_and_searches_the_pages_shared_with_it(
    engine: tuple[TestClient, Rpc], vendors: dict[str, Any], fake_openai: FakeOpenAI
) -> None:
    _, rpc = engine
    notion: Notion = vendors["notion"]

    connection = _add_key(rpc, "notion", NOTION_SECRET)["connection"]
    result = run_tool(
        fake_openai, rpc, "SearchNotion", {"connection": connection["id"], "query": "Pilot"}
    )

    assert connection["workspace"] == {"id": "workspace-one", "name": "Acme", "address": ""}
    # An integration has its name, kept as Notion writes it, and no email.
    assert (connection["name"], connection["address"]) == ("Atlas", "")
    assert connection["products"] == ["Notion"]
    assert result["items"][0]["title"] == "Pilot"
    search = notion.requests[-1]
    assert search.headers["authorization"] == f"Bearer {NOTION_SECRET}"
    assert json.loads(search.content)["query"] == "Pilot"


def test_a_wrong_notion_secret_is_refused_and_nothing_is_kept(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine

    added = _add_key(rpc, "notion", "ntn_" + "w" * 46)

    assert added["refused"] == (
        "Notion didn't take that secret. Copy your integration's secret again and paste it here."
    )
    assert rpc.call("connection.list")["connections"] == []
