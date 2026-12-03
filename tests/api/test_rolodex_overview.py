"""A Rolodex page's overview over /ws: the app reads a page folded into its sections, word for word,
each with its preview; a page with no overview, or one whose words changed since it was written,
has Atlas write a fresh one, once, by one small call saved through the page's guarded write (a
History entry), and the app hears rolodex.changed; an answer over the limits is asked again once,
naming each limit it broke, a preview still over its limit is left out, and an answer whose other
lines are still over is never written and that version of the page isn't asked again
(docs/adr/2026-11-07-a-rolodex-page-leads-with-a-short-overview.md)."""

import json
import time
from collections.abc import Callable
from contextlib import closing
from typing import Any

import pytest
import yaml

from atlas.store.db import connect
from atlas.store.rolodex_history import history
from atlas.store.rolodex_overview import fingerprint
from atlas.store.rolodex_page_checks import words_of
from atlas.store.rolodex_pages import Change, read, write
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_page_overview_call as is_overview_call
from tests.waits import HANG_GUARD, quiet_for, until

type Json = dict[str, Any]

PATH = "people/sasha-swamynathan.md"
WORDS = (
    "\n# Sasha Swamynathan\n\n"
    "Sasha works with the user on Atlas.\n\n"
    "**Whose move it is: the user's.** He has asked for a review of PR #94 since 19 Oct.\n\n"
    "Uncertainties: whether the catch-ups since 22 Oct happened.\n"
)
ANSWER: Json = {
    "who": "Sasha co-founded Esoteria with you and reviews Atlas's pull requests.",
    "standing": [
        {"move": "user", "text": "Review PR #94; he has asked since 19 Oct."},
        {"move": "none", "text": "The Daily Catch-Up runs at 22:30 IST."},
    ],
    "next": "Review PR #94 before tonight's catch-up.",
    "sections": [
        {"heading": "About them", "preview": "Co-founder working on Atlas with you"},
        {"heading": "Whose move it is: yours", "preview": "His review request on PR #94"},
        {"heading": "Uncertainties", "preview": "Whether recent catch-ups happened"},
    ],
}


def _top(overview: Json | None = None, handles: tuple[str, ...] = ("sasha@example.com",)) -> str:
    top: Json = {
        "kind": "person",
        "name": "Sasha Swamynathan",
        "handles": list(handles),
        "relationship": "unsure",
        "updated": "2026-11-07",
    }
    if overview is not None:
        top["overview"] = overview
    return f"---\n{yaml.safe_dump(top, sort_keys=False)}---\n"


def _write(text: str) -> None:
    write([Change(PATH, text)], by="atlas", why="reading")


def _page(rpc: Rpc) -> Json:
    page = rpc.call("rolodex.page", {"path": PATH})["page"]
    assert page is not None
    return page


def _until(rpc: Rpc, done: Callable[[Json], bool]) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        page = _page(rpc)
        if done(page):
            return page
        assert time.monotonic() < deadline, page
        time.sleep(0.05)


def _overview_calls(fake_openai: FakeOpenAI) -> list[Json]:
    return [body for body in fake_openai.side_requests if is_overview_call(body)]


@pytest.fixture
def answered(fake_openai: FakeOpenAI) -> FakeOpenAI:
    fake_openai.reply(json.dumps(ANSWER), when=is_overview_call)
    return fake_openai


def test_a_page_reads_folded_into_its_sections_word_for_word(
    rpc: Rpc, answered: FakeOpenAI
) -> None:
    _write(_top() + WORDS)

    page = _page(rpc)

    assert [(s["heading"], s["markdown"]) for s in page["sections"]] == [
        ("About them", "Sasha works with you on Atlas."),
        (
            "Whose move it is: yours",
            "**Whose move it is: yours.** He has asked for a review of PR #94 since 19 Oct.",
        ),
        ("Uncertainties", "Uncertainties: whether the catch-ups since 22 Oct happened."),
    ]


def test_opening_a_page_without_one_has_atlas_write_its_overview_once(
    rpc: Rpc, answered: FakeOpenAI
) -> None:
    _write(_top() + WORDS)

    assert _page(rpc)["overview"] is None
    page = _until(rpc, lambda page: page["overview"] is not None)

    assert page["overview"] == {
        "who": ANSWER["who"],
        "standing": ANSWER["standing"],
        "next": ANSWER["next"],
        "written": page["overview"]["written"],
    }
    assert [s["preview"] for s in page["sections"]] == [
        "Co-founder working on Atlas with you",
        "His review request on PR #94",
        "Whether recent catch-ups happened",
    ]
    # Saved through the guarded write, as a change History shows.
    assert history(PATH)[0].why == "Wrote the page's overview"
    # The words sent are the whole page, said to the user.
    [asked] = _overview_calls(answered)
    assert "PR #94 since 19 Oct" in json.dumps(asked["input"])
    _page(rpc)
    assert len(_overview_calls(answered)) == 1


def test_writing_an_overview_keeps_the_pages_other_fields_as_written(
    rpc: Rpc, answered: FakeOpenAI
) -> None:
    # Fix brief 2026-11-16 (item 2): the overview's write read the top block with
    # yaml.safe_load, so a `+14155550100` handle read as a number and the write was refused.
    phone = "+14155550100"
    # As the model writes it: the phone unquoted, which the page store reads as text.
    _write(_top(handles=("sasha@example.com", phone)).replace(f"'{phone}'", phone) + WORDS)

    _until(rpc, lambda page: page["overview"] is not None)

    page = read(PATH)
    assert page is not None and page.top is not None
    assert page.top.fields["handles"] == ["sasha@example.com", "+14155550100"]


def test_a_page_whose_words_changed_since_its_overview_shows_none_until_a_fresh_one(
    rpc: Rpc, answered: FakeOpenAI
) -> None:
    old: Json = {
        "who": "Sasha reviews pull requests.",
        "standing": [],
        "sections": {},
        "written": "2026-11-01",
        "of": fingerprint("words from before"),
    }
    _write(_top(old) + WORDS)

    assert _page(rpc)["overview"] is None
    page = _until(rpc, lambda page: page["overview"] is not None)

    assert page["overview"]["who"] == ANSWER["who"]


def _words(count: int) -> str:
    return " ".join(["word"] * count)


def _calls_until(fake_openai: FakeOpenAI, count: int) -> list[Json]:
    deadline = time.monotonic() + HANG_GUARD
    while len(_overview_calls(fake_openai)) < count:
        assert time.monotonic() < deadline, _overview_calls(fake_openai)
        time.sleep(0.05)
    return _overview_calls(fake_openai)


def test_an_answer_a_few_words_over_is_asked_again_naming_the_limit_and_the_second_is_written(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    """ESO-529: a standing point of 27 words threw the whole overview away, and the page showed
    no At a glance until the engine restarted."""
    long_point = {"move": "user", "text": _words(27)}
    fake_openai.reply(json.dumps({**ANSWER, "standing": [long_point]}), when=is_overview_call)
    fake_openai.reply(json.dumps(ANSWER), when=is_overview_call)
    _write(_top() + WORDS)

    page = _until(rpc, lambda page: page["overview"] is not None)

    assert page["overview"]["standing"] == ANSWER["standing"]
    calls = _overview_calls(fake_openai)
    assert len(calls) == 2
    asked_again = json.dumps(calls[1]["input"])
    assert _words(27) in asked_again
    assert "overview.standing[0].text is at most 25 words (it has 27)" in asked_again
    with closing(connect()) as database:
        tasks = database.execute("SELECT task FROM usage").fetchall()
    assert tasks == [("rolodex",), ("rolodex",)]


def test_a_preview_still_over_its_limit_when_asked_again_is_left_out(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    sections = [{"heading": "About them", "preview": _words(14)}, *ANSWER["sections"][1:]]
    for _ in range(2):
        fake_openai.reply(json.dumps({**ANSWER, "sections": sections}), when=is_overview_call)
    _write(_top() + WORDS)

    page = _until(rpc, lambda page: page["overview"] is not None)

    assert page["overview"]["who"] == ANSWER["who"]
    assert [s["preview"] for s in page["sections"]] == [
        None,
        "His review request on PR #94",
        "Whether recent catch-ups happened",
    ]
    assert len(_overview_calls(fake_openai)) == 2


def test_the_first_answer_without_its_long_preview_is_kept_when_the_second_runs_over(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    sections = [{"heading": "About them", "preview": _words(14)}, *ANSWER["sections"][1:]]
    fake_openai.reply(json.dumps({**ANSWER, "sections": sections}), when=is_overview_call)
    fake_openai.reply(json.dumps({**ANSWER, "who": _words(41)}), when=is_overview_call)
    _write(_top() + WORDS)

    page = _until(rpc, lambda page: page["overview"] is not None)

    assert page["overview"]["who"] == ANSWER["who"]
    assert page["sections"][0]["preview"] is None
    assert len(_overview_calls(fake_openai)) == 2


@pytest.mark.parametrize(
    "over",
    [
        {"who": _words(41)},
        {"standing": [{"move": "user", "text": _words(26)}]},
        {"next": _words(21)},
    ],
)
def test_an_answer_still_over_when_asked_again_is_never_written_or_asked_again_for_that_version(
    rpc: Rpc, fake_openai: FakeOpenAI, over: Json
) -> None:
    for _ in range(2):
        fake_openai.reply(json.dumps({**ANSWER, **over}), when=is_overview_call)
    _write(_top() + WORDS)

    _page(rpc)
    _calls_until(fake_openai, 2)
    time.sleep(0.2)

    assert _page(rpc)["overview"] is None
    assert len(_overview_calls(fake_openai)) == 2
    assert history(PATH)[0].why == "reading"


@pytest.mark.parametrize(("last_touch", "shown"), [("2026-09-18", None), ("2026-09-19", "Call.")])
def test_an_overviews_next_step_is_not_shown_once_three_quiet_weeks_have_lapsed_it(
    rpc: Rpc, fake_openai: FakeOpenAI, last_touch: str, shown: str | None
) -> None:
    """ESO-177: "Next: name times for a scoping call" stood under At a glance though the last
    touch was 8 April. The fixtures' clock reads 2026-10-09; the overview stays fresh meanwhile,
    as it was written from words that haven't changed."""
    text = _top() + WORDS
    fresh: Json = {
        "who": "Sasha co-founded Esoteria with you.",
        "standing": [{"move": "user", "text": "Review PR #94."}],
        "next": "Call.",
        "sections": {"About them": "Co-founder"},
        "written": "2026-09-01",
        "of": fingerprint(words_of(text)),
    }
    top = _top(fresh).replace("updated:", f"last_touch: {last_touch}\nupdated:")
    _write(top + WORDS)

    overview = _page(rpc)["overview"]

    assert overview["standing"] == [{"move": "user", "text": "Review PR #94."}]
    assert overview["next"] == shown


def test_a_fresh_overview_is_shown_and_never_asked_for(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    text = _top() + WORDS
    fresh: Json = {
        "who": "Sasha co-founded Esoteria with you.",
        "standing": [{"move": "user", "text": "Review PR #94."}],
        "sections": {"About them": "Co-founder"},
        "written": "2026-11-07",
        "of": fingerprint(words_of(text)),
    }
    _write(_top(fresh) + WORDS)

    page = _page(rpc)

    assert page["overview"]["who"] == "Sasha co-founded Esoteria with you."
    assert page["sections"][0]["preview"] == "Co-founder"
    time.sleep(0.2)
    assert _overview_calls(fake_openai) == []


def test_an_overview_that_raced_a_top_block_change_is_saved_on_the_page_as_it_is_now(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _write(_top() + WORDS)
    touched = _top().replace("updated:", "last_touch: '2026-11-08'\nupdated:") + WORDS

    def touches_land_meanwhile(body: Json) -> bool:
        if not is_overview_call(body):
            return False
        now = read(PATH)
        if now is not None and "last_touch" not in now.text:
            write([Change(PATH, touched, now.version)], by="atlas", why="touches")
        return True

    fake_openai.reply(json.dumps(ANSWER), when=touches_land_meanwhile)

    page = _until(rpc, lambda page: page["overview"] is not None)

    assert page["overview"]["who"] == ANSWER["who"]
    assert [change.why for change in history(PATH)] == [
        "Wrote the page's overview",
        "touches",
        "reading",
    ]
    now = read(PATH)
    assert now is not None and "last_touch: '2026-11-08'" in now.text
    assert len(_overview_calls(fake_openai)) == 1


def _thin_page(company: str = "companies/globex") -> str:
    top: Json = {
        "kind": "person",
        "name": "Marcus Lee",
        "handles": ["marcus@globex.com"],
        "company": company,
        "title": "Head of Procurement",
        "relationship": "prospect",
        "updated": "2026-11-25",
    }
    text = f"---\n{yaml.safe_dump(top, sort_keys=False)}---\n\n# Marcus Lee\n\n"
    return text + f"Head of Procurement at [[{company}]].\n"


THIN = "people/marcus-lee.md"
NOTHING: Json = {"who": "", "standing": [], "next": None, "sections": []}


def _saved_overview(path: str) -> object:
    page = read(path)
    assert page is not None and page.top is not None
    return page.top.fields.get("overview")


def test_a_page_saying_nothing_beyond_its_heading_gets_no_overview_from_one_call(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    write([Change(THIN, _thin_page())], by="atlas", why="read seed-contacts.csv", from_code=True)
    fake_openai.reply(json.dumps(NOTHING), when=is_overview_call)

    rpc.call("rolodex.page", {"path": THIN})
    _calls_until(fake_openai, 1)
    until(lambda: _saved_overview(THIN) is not None)

    page = rpc.call("rolodex.page", {"path": THIN})["page"]
    assert page["overview"] is None
    # History said "Wrote the page's overview", with an Undo, on a page showing none.
    changes = rpc.call("rolodex.history", {"path": THIN})["changes"]
    assert [change["why"] for change in changes] == ["read seed-contacts.csv"]
    assert [section["preview"] for section in page["sections"]] == [None]
    assert quiet_for(0.3, lambda: len(_overview_calls(fake_openai)) > 1)
    [asked] = _overview_calls(fake_openai)
    assert "Marcus Lee, Head of Procurement at Globex" in json.dumps(asked["input"])


def test_the_heading_sent_names_the_company_as_the_app_shows_it(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    company = "---\nkind: company\nname: Globex Corporation\nupdated: 2026-11-25\n---\n"
    write(
        [Change("companies/globex.md", company), Change(THIN, _thin_page())],
        by="atlas",
        why="read seed-contacts.csv",
        from_code=True,
    )
    fake_openai.reply(json.dumps(NOTHING), when=is_overview_call)

    shown = rpc.call("rolodex.page", {"path": THIN})["page"]
    [asked] = _calls_until(fake_openai, 1)

    assert shown["entry"]["company_name"] == "Globex Corporation"
    assert "Marcus Lee, Head of Procurement at Globex Corporation" in json.dumps(asked["input"])


def test_an_answer_with_no_who_but_other_lines_is_asked_again_for_its_who(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(json.dumps({**ANSWER, "who": ""}), when=is_overview_call)
    fake_openai.reply(json.dumps(ANSWER), when=is_overview_call)
    _write(_top() + WORDS)

    page = _until(rpc, lambda page: page["overview"] is not None)

    assert page["overview"]["who"] == ANSWER["who"]
    assert page["overview"]["standing"] == ANSWER["standing"]
    calls = _overview_calls(fake_openai)
    assert len(calls) == 2
    assert "overview.who is required" in json.dumps(calls[1]["input"])


def test_an_answer_whose_only_lines_were_previews_over_their_limit_is_not_saved_as_saying_nothing(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    """Leaving out the long previews left nothing, saved as the page saying nothing beyond its
    heading, though the page has words."""
    over = {**NOTHING, "sections": [{"heading": "About them", "preview": _words(14)}]}
    for _ in range(2):
        fake_openai.reply(json.dumps(over), when=is_overview_call)
    _write(_top() + WORDS)

    _page(rpc)
    _calls_until(fake_openai, 2)

    assert quiet_for(0.3, lambda: _saved_overview(PATH) is not None)
    assert _page(rpc)["overview"] is None
    assert len(_overview_calls(fake_openai)) == 2


def test_a_page_with_no_words_is_never_sent_for_an_overview(rpc: Rpc, answered: FakeOpenAI) -> None:
    empty = "---\nkind: person\nname: Empty\nrelationship: not_needed\nupdated: 2026-11-07\n---\n"
    write([Change("people/empty.md", empty)], by="atlas", why="made by code", from_code=True)

    page = rpc.call("rolodex.page", {"path": "people/empty.md"})["page"]

    assert page["overview"] is None
    assert quiet_for(0.3, lambda: _overview_calls(answered))


def test_an_answer_with_plain_text_where_a_point_or_section_belongs_is_written_from_the_rest(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    """ESO-359: a model answer once held a string in its sections list, and writing the overview
    crashed, leaving the page with none."""
    mixed = {
        **ANSWER,
        "standing": [
            "It is your move.",
            {"move": ["user"], "text": "A move that isn't one"},
            {"move": "user", "text": None},
            *ANSWER["standing"],
        ],
        "sections": [
            "About them: co-founder",
            {"heading": ["About them"], "preview": "A heading that isn't one"},
            *ANSWER["sections"],
        ],
    }
    fake_openai.reply(json.dumps(mixed), when=is_overview_call, off_schema=True)
    _write(_top() + WORDS)

    page = _until(rpc, lambda page: page["overview"] is not None)

    assert page["overview"]["standing"] == ANSWER["standing"]
    assert [s["preview"] for s in page["sections"]] == [
        "Co-founder working on Atlas with you",
        "His review request on PR #94",
        "Whether recent catch-ups happened",
    ]
    assert len(_overview_calls(fake_openai)) == 1
