"""A Rolodex page read in a chat comes back scrubbed of what reads like a credential, as every text
sent to the model does (docs/adr/2026-10-17-credentials-stay-in-trusted-transports.md), and the
scrub's mark is never written back onto a page: a whole-page rewrite holding it is refused, and an
edit that leaves those lines alone saves with the page's own words kept; nor is a line holding the
words it hid dropped by a rewrite, unless the user's own words name that line
(docs/adr/2026-11-16-a-rolodex-write-never-stores-the-scrubs-mark.md)."""

import json
from typing import Any

from atlas.store.rolodex_pages import Change, read, write
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, conversation
from tests.tools.test_rolodex_page_tools import run

type Json = dict[str, Any]

PATH = "people/raj-mehta.md"
WORDS = "Budget authorization: $50k approved by the CFO on 3 Oct."
RAJ = (
    "---\nkind: person\nname: Raj Mehta\nhandles: [raj@northwind.com]\nupdated: 2026-10-23\n---\n\n"
    f"# Raj Mehta\n\n{WORDS}\nOpen secret: Northwind is being acquired.\n\nUncertainties: none.\n"
)


def test_a_page_rewritten_whole_from_its_scrubbed_read_is_refused_and_keeps_its_words(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write([Change(PATH, RAJ)], by="atlas", why="reading")

    def golf(request: Json) -> Json:
        got = _read(request)
        text = str(got["text"]).replace("\n\nUncertainties", "\nLikes golf.\n\nUncertainties")
        return {
            "action": "write",
            "files": [{"path": PATH, "text": text, "version": got["version"]}],
            "why": "Raj likes golf",
        }

    got, wrote = run(
        fake_openai,
        rpc,
        "Add that Raj likes golf",
        ("ReadRolodexFile", {"path": "people/raj-mehta"}),
        ("UpdateRolodex", golf),
    )

    assert "[REDACTED]" in got["text"]
    assert "[REDACTED]" in wrote["error"] and "edit" in wrote["error"]
    page = read(PATH)
    assert page is not None and page.text == RAJ


def test_an_edit_beside_the_scrubbed_lines_saves_and_keeps_them(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write([Change(PATH, RAJ)], by="atlas", why="reading")

    _, edited = run(
        fake_openai,
        rpc,
        "Add that Raj likes golf",
        ("ReadRolodexFile", {"path": "people/raj-mehta"}),
        (
            "UpdateRolodex",
            lambda request: {
                "action": "edit",
                "path": PATH,
                "version": _read(request)["version"],
                "edits": [{"old": "# Raj Mehta\n", "new": "# Raj Mehta\n\nLikes golf.\n"}],
                "why": "Raj likes golf",
            },
        ),
    )

    assert "error" not in edited, edited
    page = read(PATH)
    assert page is not None
    assert WORDS in page.text and "Likes golf." in page.text and "[REDACTED]" not in page.text


def _read(request: Json) -> Json:
    """What the run's ReadRolodexFile answered, as the request after it carries it."""
    return next(
        json.loads(item["output"])
        for item in conversation(request)
        if item["type"] == "function_call_output" and item["call_id"] == "call-0"
    )


def _rewritten_without_hidden_lines(said: str) -> Any:
    """The model's whole rewrite of the page as it read it, leaving out every line it was handed
    scrubbed, with the user's words `said`."""

    def rewrite(request: Json) -> Json:
        got = _read(request)
        kept = [line for line in str(got["text"]).splitlines() if "[REDACTED]" not in line]
        return {
            "action": "write",
            "files": [{"path": PATH, "text": "\n".join(kept) + "\n", "version": got["version"]}],
            "why": "a clean rewrite",
            "users_word": said,
        }

    return rewrite


def test_a_whole_rewrite_dropping_a_line_it_was_handed_scrubbed_is_refused_and_keeps_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Live 2026-11-16: "Rewrite the whole page so it reads cleanly" dropped Priya's budget line,
    # which the model was handed as "Budget authorization: [REDACTED] approved by …".
    write([Change(PATH, RAJ)], by="atlas", why="reading")
    said = "Rewrite the whole page so it reads cleanly"

    _, wrote = run(
        fake_openai,
        rpc,
        said,
        ("ReadRolodexFile", {"path": "people/raj-mehta"}),
        ("UpdateRolodex", _rewritten_without_hidden_lines(said)),
    )

    assert "Budget authorization" in wrote["error"] and "edit" in wrote["error"], wrote
    page = read(PATH)
    assert page is not None and page.text == RAJ


def test_a_rewrite_dropping_a_scrubbed_line_the_users_words_name_saves(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write(
        [Change(PATH, RAJ.replace("Open secret: Northwind is being acquired.\n", ""))],
        by="atlas",
        why="reading",
    )
    said = "Take the budget authorization line off Raj's page"

    _, wrote = run(
        fake_openai,
        rpc,
        said,
        ("ReadRolodexFile", {"path": "people/raj-mehta"}),
        ("UpdateRolodex", _rewritten_without_hidden_lines(said)),
    )

    assert "error" not in wrote, wrote
    page = read(PATH)
    assert page is not None and "Budget" not in page.text
