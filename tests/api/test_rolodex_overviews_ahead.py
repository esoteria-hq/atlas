"""A Rolodex page's overview written ahead of its first open
(docs/adr/2026-11-17-atlas-writes-a-pages-overview-ahead.md)."""

import json
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient

from atlas.api import rolodex_overviews
from atlas.api.app import create_app
from atlas.store import rolodex_top_block
from atlas.store.rolodex_history import history
from atlas.store.rolodex_pages import Change, read, write
from atlas.store.rolodex_top_block import top_fields
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_page_overview_call
from tests.waits import quiet_for, until

type Json = dict[str, Any]

SASHA = "people/sasha-swamynathan.md"
SAM = "people/sam-cole.md"


def _page(name: str, words: str) -> str:
    top = {
        "kind": "person",
        "name": name,
        "handles": [f"{name.split()[0].lower()}@example.com"],
        "relationship": "unsure",
        "updated": "2026-11-17",
    }
    return (
        f"---\n{yaml.safe_dump(top, sort_keys=False)}---\n\n# {name}\n\n{words}\n\n"
        "Uncertainties: whether the catch-ups since 22 Oct happened.\n"
    )


SASHA_PAGE = _page("Sasha Swamynathan", "Sasha asked for a review of PR #94 on 19 Oct.")
SAM_PAGE = _page("Sam Cole", "Sam runs procurement at Globex and wants a quote by Friday.")


def _answer(who: str) -> str:
    return json.dumps(
        {
            "who": who,
            "standing": [{"move": "user", "text": "It is your move."}],
            "next": None,
            "sections": [{"heading": "About them", "preview": "Who they are"}],
        }
    )


def _about(name: str) -> Callable[[Json], bool]:
    def about(body: Json) -> bool:
        return is_page_overview_call(body) and name in json.dumps(body["input"])

    return about


def _calls_about(fake_openai: FakeOpenAI, name: str) -> list[Json]:
    return [body for body in fake_openai.side_requests if _about(name)(body)]


def _overview_written(path: str) -> bool:
    page = read(path)
    return page is not None and page.top is not None and "overview" in page.top.fields


@pytest.fixture(autouse=True)
def looks_often(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rolodex_overviews, "LOOK_EVERY", 0.05, raising=False)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"own_work": {"rolodex_overviews"}}


@contextmanager
def engine(fake_openai: FakeOpenAI, clock: MovableClock) -> Generator[TestClient]:
    app = create_app(
        openai=fake_openai.client(),
        clock=clock,
        run_briefs=False,
        own_work={"rolodex_overviews"},
        restart_within=0,
    )
    with rep_client(app) as client:
        yield client


def test_a_page_any_writer_wrote_opens_with_its_overview_already_there(
    client: TestClient, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(_answer("Sasha co-founded Esoteria with you."), when=_about("Sasha"))

    write([Change(SASHA, SASHA_PAGE)], by="atlas", why="reading")
    until(lambda: _overview_written(SASHA))

    with client.websocket_connect("/ws") as socket:
        page = Rpc(socket).call("rolodex.page", {"path": SASHA})["page"]
    assert page["overview"]["who"] == "Sasha co-founded Esoteria with you."
    assert page["sections"][0]["preview"] == "Who they are"
    assert len(_calls_about(fake_openai, "Sasha")) == 1


def test_a_page_with_no_overview_gets_one_when_the_engine_starts(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    write([Change(SASHA, SASHA_PAGE)], by="atlas", why="reading")
    fake_openai.reply(_answer("Sasha co-founded Esoteria with you."), when=_about("Sasha"))

    with engine(fake_openai, clock):
        until(lambda: _overview_written(SASHA))

    assert len(_calls_about(fake_openai, "Sasha")) == 1


def test_a_page_with_nothing_beyond_its_heading_does_not_hold_up_the_next_page(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    newer = SASHA_PAGE.replace("2026-11-17", "2026-11-18")
    write([Change(SASHA, newer), Change(SAM, SAM_PAGE)], by="atlas", why="reading")
    nothing: Json = {"who": "", "standing": [], "next": None, "sections": []}
    fake_openai.reply(json.dumps(nothing), when=_about("Sasha"))
    fake_openai.reply(_answer("Sam runs procurement at Globex."), when=_about("Sam"))

    with engine(fake_openai, clock):
        until(lambda: _overview_written(SAM))

    assert len(_calls_about(fake_openai, "Sasha")) == 1


def test_a_page_with_nothing_beyond_its_heading_is_not_asked_again_after_a_restart(
    fake_openai: FakeOpenAI, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    write([Change(SASHA, SASHA_PAGE)], by="atlas", why="reading")
    nothing: Json = {"who": "", "standing": [], "next": None, "sections": []}
    fake_openai.reply(json.dumps(nothing), when=_about("Sasha"))
    with engine(fake_openai, clock):
        until(lambda: _overview_written(SASHA))

    monkeypatch.setattr(rolodex_overviews, "_asked", set[tuple[str, str, str]]())
    with engine(fake_openai, clock) as client:
        assert quiet_for(0.5, lambda: len(_calls_about(fake_openai, "Sasha")) > 1)
        with client.websocket_connect("/ws") as socket:
            page = Rpc(socket).call("rolodex.page", {"path": SASHA})["page"]
        assert page["overview"] is None
        assert quiet_for(0.3, lambda: len(_calls_about(fake_openai, "Sasha")) > 1)

        now = read(SASHA)
        assert now is not None
        changed = now.text.replace("19 Oct", "20 Oct")
        write([Change(SASHA, changed, base=now.version)], by="atlas", why="reading")
        until(lambda: len(_calls_about(fake_openai, "Sasha")) == 2)


def test_a_call_that_failed_is_not_made_again_for_the_same_words(
    client: TestClient, fake_openai: FakeOpenAI
) -> None:
    write([Change(SASHA, SASHA_PAGE)], by="atlas", why="reading")
    until(lambda: _calls_about(fake_openai, "Sasha"))

    fake_openai.reply(_answer("Sam runs procurement at Globex."), when=_about("Sam"))
    write([Change(SAM, SAM_PAGE)], by="atlas", why="reading")
    until(lambda: _overview_written(SAM))

    assert quiet_for(0.5, lambda: len(_calls_about(fake_openai, "Sasha")) > 1)
    assert history(SASHA)[0].why == "reading"


def test_looking_for_a_page_to_write_reads_no_pages_top_block_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write([Change(SASHA, SASHA_PAGE), Change(SAM, SAM_PAGE)], by="atlas", why="reading")
    reads: list[str] = []

    def counted(raw: str) -> object:
        reads.append(raw)
        return top_fields(raw)

    monkeypatch.setattr(rolodex_top_block, "top_fields", counted)

    waiting = rolodex_overviews._next_waiting(0.0)  # pyright: ignore[reportPrivateUsage] - counts what one look reads
    assert waiting == SAM
    assert reads == []
