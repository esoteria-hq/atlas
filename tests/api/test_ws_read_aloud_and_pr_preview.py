"""Tests for read-only `voice.read_aloud` and `github.pr_preview` WebSocket RPCs."""

from __future__ import annotations

import base64
import json
from collections.abc import Generator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest

from atlas import local_tts
from atlas.api import github as github_api
from atlas.api.app import create_app
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.integrations import deepgram_speak
from atlas.integrations.providers import Providers
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_openai import FakeOpenAI


def _connect_github(client: Any, rpc: Rpc, code: str = "github-code") -> str:
    url = str(rpc.call("connection.start", {"provider": "github"})["url"])
    state = dict(parse_qsl(urlsplit(url).query))["state"]
    response = client.get("/oauth/callback", params={"state": state, "code": code})
    assert response.status_code == 200, response.text
    conns = [c for c in rpc.call("connection.list")["connections"] if c["provider"] == "github"]
    return str(conns[-1]["id"])


@contextmanager
def _github_app(
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    github: FakeGitHub | None = None,
) -> Generator[tuple[Any, Rpc]]:
    providers = Providers(github.provider()) if github is not None else Providers()
    app = create_app(
        openai=fake_openai.client(),
        providers=providers,
        clock=clock,
        learn_your_voice=False,
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        yield client, Rpc(socket)


def test_read_aloud_speaks_locally_and_splits_segments(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    spoken_calls: list[tuple[str, str]] = []

    async def fake_local_speak(text: str, voice_id: str, model: Any, downloads: Any) -> bytes:
        spoken_calls.append((text, voice_id))
        return f"ID3-local:{text}".encode()

    def _noop_prefetch(_self: local_tts.LocalTtsDownloads, _model: Any) -> None:
        return None

    monkeypatch.setattr(local_tts, "speak", fake_local_speak)
    monkeypatch.setattr(local_tts.LocalTtsDownloads, "prefetch", _noop_prefetch)

    long_reply = "Sentence about quarterly metrics. " * 25
    first = rpc.call("voice.read_aloud", {"text": long_reply, "segment": 0})
    rest = [
        rpc.call("voice.read_aloud", {"text": long_reply, "segment": segment})
        for segment in range(1, first["total_segments"])
    ]

    assert first["segment"] == 0
    assert first["truncated"] is False
    assert first["media_type"] == "audio/mpeg"
    assert base64.b64decode(first["data"]).startswith(b"ID3-local:")
    assert [answer["segment"] for answer in rest] == list(range(1, first["total_segments"]))
    assert len(spoken_calls[0][0]) <= 120
    assert " ".join(text for text, _ in spoken_calls) == long_reply.strip()


def test_read_aloud_rejects_empty_text_and_bad_segment(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as empty_err:
        rpc.call("voice.read_aloud", {"text": "   \n  "})
    assert empty_err.value.code == RpcErrorCode.INVALID_PARAMS

    with pytest.raises(RpcError) as seg_err:
        rpc.call("voice.read_aloud", {"text": "Short reply.", "segment": 3})
    assert seg_err.value.code == RpcErrorCode.INVALID_PARAMS


def test_read_aloud_reports_unavailable_when_tts_fails(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401, json={"err_code": "INVALID_AUTH", "err_msg": "Invalid credentials."}
        )

    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-key")
    monkeypatch.setattr(
        deepgram_speak,
        "http_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(refuse)),
    )

    with pytest.raises(RpcError) as failed:
        rpc.call("voice.read_aloud", {"text": "Hello from Atlas."})

    assert failed.value.code == RpcErrorCode.UNAVAILABLE
    assert failed.value.message


def _no_gh(_owner: str, _repo: str, _number: int) -> dict[str, object] | None:
    return None


def test_pr_preview_resolves_metadata_via_connected_github(
    fake_openai: FakeOpenAI, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    github_api.clear_pr_preview_cache()
    monkeypatch.setattr(github_api, "_fetch_pr_via_gh", _no_gh)
    github = FakeGitHub(clock)
    github.answers[("GET", "/repos/acme/atlas/pulls/42")] = {
        "number": 42,
        "title": "Add security key guard",
        "state": "open",
        "draft": False,
        "merged": False,
        "html_url": "https://github.com/acme/atlas/pull/42",
        "user": {"login": "octocat"},
        "head": {"ref": "feat/otp-guard"},
        "base": {"ref": "main"},
        "additions": 128,
        "deletions": 14,
    }
    github.answers[("GET", "/repos/acme/atlas/pulls/43")] = {
        "number": 43,
        "title": "Ship dark mode polish",
        "state": "closed",
        "draft": False,
        "merged": True,
        "html_url": "https://github.com/acme/atlas/pull/43",
        "user": {"login": "dana"},
        "head": {"ref": "polish/dark"},
        "base": {"ref": "main"},
        "additions": 30,
        "deletions": 5,
    }
    github.answers[("GET", "/repos/acme/atlas/pulls/44")] = {
        "number": 44,
        "title": "WIP draft experiment",
        "state": "open",
        "draft": True,
        "merged": False,
        "html_url": "https://github.com/acme/atlas/pull/44",
        "user": {"login": "alex"},
        "head": {"ref": "wip/test"},
        "base": {"ref": "main"},
        "additions": 10,
        "deletions": 2,
    }

    with _github_app(fake_openai, clock, github=github) as (client, rpc):
        _connect_github(client, rpc)
        open_pr = rpc.call("github.pr_preview", {"owner": "acme", "repo": "atlas", "number": 42})
        merged_pr = rpc.call("github.pr_preview", {"owner": "acme", "repo": "atlas", "number": 43})
        draft_pr = rpc.call("github.pr_preview", {"owner": "acme", "repo": "atlas", "number": 44})

    assert open_pr == {
        "pr": {
            "owner": "acme",
            "repo": "atlas",
            "number": 42,
            "title": "Add security key guard",
            "state": "open",
            "author": "octocat",
            "head_branch": "feat/otp-guard",
            "base_branch": "main",
            "additions": 128,
            "deletions": 14,
            "url": "https://github.com/acme/atlas/pull/42",
        }
    }
    assert merged_pr["pr"]["state"] == "merged"
    assert draft_pr["pr"]["state"] == "draft"


def test_pr_preview_respects_selected_repos_and_falls_back_to_gh(
    fake_openai: FakeOpenAI, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    github_api.clear_pr_preview_cache()
    gh_calls: list[tuple[str, str, int]] = []

    def fake_gh(owner: str, repo: str, number: int) -> dict[str, object] | None:
        gh_calls.append((owner, repo, number))
        if (owner, repo, number) == ("acme", "cli-only", 7):
            return {
                "number": 7,
                "title": "Local CLI PR",
                "state": "closed",
                "draft": False,
                "merged_at": None,
                "html_url": "https://github.com/acme/cli-only/pull/7",
                "user": {"login": "dev"},
                "head": {"ref": "fix/cli"},
                "base": {"ref": "main"},
                "additions": 4,
                "deletions": 1,
            }
        return None

    monkeypatch.setattr(github_api, "_fetch_pr_via_gh", fake_gh)
    github = FakeGitHub(clock)
    github.answers[("GET", "/repos/acme/unselected")] = {"id": 999, "full_name": "acme/unselected"}
    github.answers[("GET", "/repos/acme/unselected/pulls/9")] = {
        "number": 9,
        "title": "Secret PR",
        "state": "open",
    }

    with _github_app(fake_openai, clock, github=github) as (client, rpc):
        conn_id = _connect_github(client, rpc)
        rpc.call("github.select", {"connection_id": conn_id, "repository_ids": [2]})

        hidden = rpc.call("github.pr_preview", {"owner": "acme", "repo": "unselected", "number": 9})
        from_gh = rpc.call("github.pr_preview", {"owner": "acme", "repo": "cli-only", "number": 7})

    assert hidden == {"pr": None}
    assert from_gh["pr"]["title"] == "Local CLI PR"
    assert from_gh["pr"]["state"] == "closed"
    assert ("acme", "cli-only", 7) in gh_calls


def test_pr_preview_returns_null_when_unconnected_or_erroring_and_caches_success(
    fake_openai: FakeOpenAI, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    github_api.clear_pr_preview_cache()
    monkeypatch.setattr(github_api, "_fetch_pr_via_gh", _no_gh)

    with _github_app(fake_openai, clock) as (_client, rpc):
        offline = rpc.call("github.pr_preview", {"owner": "acme", "repo": "atlas", "number": 1})
        assert offline == {"pr": None}

        with pytest.raises(RpcError) as bad_slug:
            rpc.call("github.pr_preview", {"owner": "..", "repo": "atlas", "number": 1})
        assert bad_slug.value.code == RpcErrorCode.INVALID_PARAMS

    github = FakeGitHub(clock)
    github.answers[("GET", "/repos/acme/atlas/pulls/55")] = {
        "number": 55,
        "title": "Initial title",
        "state": "open",
        "draft": False,
        "merged": False,
        "html_url": "https://github.com/acme/atlas/pull/55",
        "user": {"login": "octocat"},
        "head": {"ref": "a"},
        "base": {"ref": "main"},
        "additions": 1,
        "deletions": 0,
    }
    with _github_app(fake_openai, clock, github=github) as (client, rpc):
        _connect_github(client, rpc)
        first = rpc.call("github.pr_preview", {"owner": "acme", "repo": "atlas", "number": 55})
        count_after_first = sum(1 for r in github.requests if r.url.path.endswith("/pulls/55"))
        github.answers[("GET", "/repos/acme/atlas/pulls/55")] = {
            **github.answers[("GET", "/repos/acme/atlas/pulls/55")],
            "title": "Updated title",
        }
        cached = rpc.call("github.pr_preview", {"owner": "acme", "repo": "atlas", "number": 55})
        count_after_cached = sum(1 for r in github.requests if r.url.path.endswith("/pulls/55"))

        clock.now += timedelta(minutes=6)
        refreshed = rpc.call("github.pr_preview", {"owner": "acme", "repo": "atlas", "number": 55})

    assert first["pr"]["title"] == "Initial title"
    assert cached["pr"]["title"] == "Initial title"
    assert count_after_first == count_after_cached == 1
    assert refreshed["pr"]["title"] == "Updated title"
    assert json.dumps(refreshed)
