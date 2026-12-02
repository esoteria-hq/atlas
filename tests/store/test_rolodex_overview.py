"""A Rolodex page's overview, through the page store: its limits are checked with the top block on
every write, whoever writes it, and refused naming the limit; a page without one is written as
before (code writes it when the app opens the page). Sizes from the user, 2026-11-07: four to five
lines, who in one or two sentences, two or three points of where things stand, a next step."""

from typing import Any

import pytest
import yaml

from atlas.store.rolodex_overview import fingerprint, of_top
from atlas.store.rolodex_pages import Change, Refused, read, write

WORDS = "\n# Priya Shah\n\nPriya runs the Northwind pilot.\n\nUncertainties: none.\n"
OVERVIEW: dict[str, Any] = {
    "who": "Priya Shah is VP Sales at Northwind and runs the pilot you are selling them; she"
    " signs off on the expansion.",
    "standing": [
        {"move": "user", "text": "Send her the pricing she asked for on 21 Oct, due Friday."},
        {"move": "them", "text": "She is checking the security review with Raj."},
    ],
    "next": "Send pricing before Friday's call.",
    "sections": {"About them": "VP Sales running the pilot"},
    "written": "2026-11-07",
    "of": fingerprint("# Priya Shah\n\nPriya runs the Northwind pilot.\n\nUncertainties: none."),
}


def _page(overview: object | None) -> str:
    top: dict[str, Any] = {
        "kind": "person",
        "name": "Priya Shah",
        "handles": ["priya@northwind.com"],
        "updated": "2026-11-07",
    }
    if overview is not None:
        top["overview"] = overview
    return f"---\n{yaml.safe_dump(top, sort_keys=False)}---\n{WORDS}"


def _write(text: str) -> None:
    write([Change("people/priya-shah.md", text)], by="atlas", why="reading")


def test_an_overview_within_its_limits_is_written_and_read_back() -> None:
    _write(_page(OVERVIEW))

    page = read("people/priya-shah.md")
    assert page is not None and page.top is not None
    overview = of_top(page.top.fields)
    assert overview is not None
    assert [point.move for point in overview.standing] == ["user", "them"]
    assert overview.next == "Send pricing before Friday's call."


def test_an_overview_saying_nothing_is_written_and_read_back_as_saying_nothing() -> None:
    """ESO-544: a page with nothing beyond its heading keeps its answer, so it isn't asked again."""
    nothing: dict[str, Any] = {
        "who": "",
        "standing": [],
        "sections": {},
        "written": "2026-11-26",
        "of": "0" * 12,
    }
    _write(_page(nothing))

    page = read("people/priya-shah.md")
    assert page is not None and page.top is not None
    overview = of_top(page.top.fields)
    assert overview is not None and overview.says_nothing


def test_a_page_without_an_overview_is_written_as_before() -> None:
    _write(_page(None))

    page = read("people/priya-shah.md")
    assert page is not None and page.top is not None and of_top(page.top.fields) is None


@pytest.mark.parametrize(
    ("change", "limit"),
    [
        ({"who": " ".join(["word"] * 41)}, "overview.who is at most 40 words (it has 41)"),
        (
            {"standing": [{"move": "user", "text": "Reply."}] * 4},
            "overview.standing has at most 3 points",
        ),
        (
            {"standing": [{"move": "user", "text": " ".join(["word"] * 26)}]},
            "overview.standing[0].text is at most 25 words (it has 26)",
        ),
        ({"next": " ".join(["word"] * 21)}, "overview.next is at most 20 words (it has 21)"),
        (
            {"sections": {"About them": " ".join(["word"] * 13)}},
            "overview.sections['About them'] is at most 12 words (it has 13)",
        ),
        ({"standing": [{"move": "maybe", "text": "Reply."}]}, "move: user|them|none"),
        ({"who": ""}, "overview.who is required"),
        ({"story": "The whole history."}, "overview has no field 'story'"),
    ],
)
def test_an_overview_over_a_limit_is_refused_naming_it(change: dict[str, Any], limit: str) -> None:
    with pytest.raises(Refused) as refused:
        _write(_page({**OVERVIEW, **change}))

    assert limit in str(refused.value)
    assert read("people/priya-shah.md") is None
