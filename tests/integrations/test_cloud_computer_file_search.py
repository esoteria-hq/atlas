"""A search of the cloud computer's files asks for at most what one answer of the service holds
(`FileSearchRequest.limit`), a page at a time, however many the caller wants."""

import pytest

from atlas.integrations.cloud_computer import Asker
from atlas.integrations.cloud_computer_files import SEARCH_PAGE, search_files
from tests.fakes.fake_cloud_computer import FakeCloudComputer

pytestmark = pytest.mark.anyio

ASKER = Asker(session_id="s1", trigger="chat", task_id="find-skills", epoch=1)


async def test_more_files_than_one_answer_holds_are_asked_for_a_page_at_a_time() -> None:
    fake = FakeCloudComputer()
    for number in range(300):
        fake.file(f"work/checkout/skill-{number:03}/SKILL.md", b"---\nname: x\n---\n")

    found = await search_files(
        fake.client(), "work/checkout", "SKILL.md", ASKER, by_name=True, wanted=256
    )

    asked = [
        (r.body["offset"], r.body["limit"]) for r in fake.requests if r.path == "/files/search"
    ]
    assert asked == [(0, SEARCH_PAGE), (SEARCH_PAGE, 256 - SEARCH_PAGE)]
    assert found.total == 300
    assert found.files == [f"work/checkout/skill-{n:03}/SKILL.md" for n in range(256)]


async def test_a_search_with_fewer_matches_than_a_page_asks_once() -> None:
    fake = FakeCloudComputer()
    fake.file("work/notes.md", b"Acme\nGlobex\nAcme again\n")

    found = await search_files(fake.client(), "work", "acme", ASKER, wanted=500)

    assert [r.body["limit"] for r in fake.requests if r.path == "/files/search"] == [SEARCH_PAGE]
    assert [match.line for match in found.matches] == [1, 3]
    assert found.counts == {"work/notes.md": 2}
