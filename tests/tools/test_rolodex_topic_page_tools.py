"""A topic page made in a chat through the Rolodex's page tools: counted by the index read,
found by a search with its people and companies, and read whole like any page
(docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md)."""

from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.tools.test_rolodex_page_tools import ensure_index, run

FUNDRAISE = """---
kind: topic
name: Series A fundraise
people: [people/omar-haddad, people/priya-shah]
companies: [companies/northwind]
updated: 2026-11-26
---

# Series A fundraise

[[people/omar-haddad]] leads the round; [[people/priya-shah]] offered a reference call.

Uncertainties: none.
"""


def test_a_topic_page_the_user_asks_for_is_counted_found_and_read_like_any_page(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    index = ensure_index()
    listed = index.text + "\n## Topics\n\n- [[topics/series-a-fundraise]]: the user's raise\n"

    wrote, contents, found, got = run(
        fake_openai,
        rpc,
        "Keep a page on the fundraise",
        (
            "UpdateRolodex",
            {
                "action": "write",
                "files": [
                    {"path": "topics/series-a-fundraise.md", "text": FUNDRAISE},
                    {"path": "index.md", "text": listed, "version": index.version},
                ],
                "why": "the fundraise",
            },
        ),
        ("ReadRolodexIndex", {}),
        ("SearchRolodex", {"words": "reference call"}),
        ("ReadRolodexFile", {"path": "topics/series-a-fundraise"}),
    )

    assert "error" not in wrote
    assert "0 deal pages and 1 topic page" in contents["message"]
    assert found["pages"][0]["path"] == "topics/series-a-fundraise.md"
    assert found["pages"][0]["kind"] == "topic"
    assert found["pages"][0]["people"] == ["people/omar-haddad", "people/priya-shah"]
    assert found["pages"][0]["companies"] == ["companies/northwind"]
    assert got["text"] == FUNDRAISE
