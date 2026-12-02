"""The cloud browser browses as a person would: it types one key at a time at a person's pace,
moves the pointer to what it clicks, and keeps the clock and languages of where its browsing
comes out (the user's own on the Mac route, the cloud computer's on the Cloud route)."""

import asyncio
import contextlib
import itertools
import random
import re
import threading
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, cast

import pytest
from aiohttp import web
from fastapi.testclient import TestClient

from cloud_computer import browsing_place
from cloud_computer.browser_errors import NotAllowed
from cloud_computer.browsing_place import CloudExit, Place, country_of
from cloud_computer.human_input import KeyPace, glide, resting_on, type_text, us_key
from tests.conftest import ASKER, Recorded, local_proxy, service_on
from tests.test_working_a_page import act, open_page, ref_of

ZONE = "Atlas-Rep-Timezone"  # allow-word: rep


def test_typing_presses_one_key_at_a_time_held_as_long_as_a_persons(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/a-person-at-the-keys.html")

    typed = act(service, "type", ref=ref_of(page, "textbox", "Note"), text="Hi, Dana!")

    assert cast(dict[str, object], typed["input"])["value"] == "Hi, Dana!"
    keys = re.search(r'Keys: (\d+), typed (".*"), shortest hold (\d+) ms', str(typed["snapshot"]))
    assert keys, typed["snapshot"]
    assert (int(keys[1]), keys[2]) == (9, '"Hi, Dana!"')
    assert int(keys[3]) >= 50


def test_a_line_break_goes_in_as_text_between_keys_never_as_enter(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/a-person-at-the-keys.html")

    typed = act(service, "type", ref=ref_of(page, "textbox", "Message"), text="Hi\nDana")

    assert cast(dict[str, object], typed["input"])["value"] == "Hi\nDana"
    assert 'Keys: 6, typed "HiDana"' in str(typed["snapshot"])


def test_a_click_comes_after_the_pointer_moves_onto_its_target(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/a-person-at-the-keys.html")
    clicked = act(service, "click", ref=ref_of(page, "button", "Go"))

    moves = re.search(r"Clicked after (\d+) pointer moves, trusted true", str(clicked["snapshot"]))
    assert moves, clicked["snapshot"]
    assert int(moves[1]) >= 8


def test_a_long_text_still_types_within_nine_seconds() -> None:
    pace = KeyPace().for_text(500)

    assert 500 * (pace.hold[1] + pace.gap[1]) <= 9.0 + 1e-9
    assert KeyPace().for_text(20) == KeyPace()


def test_a_page_slow_to_take_each_key_still_gets_the_whole_text_within_the_budget() -> None:
    received: list[str] = []

    async def slow_page(method: str, params: dict[str, Any]) -> object:
        # A page whose key handlers take 10 ms: each key's two calls wait on them.
        await asyncio.sleep(0.01)
        if method == "Input.insertText" or params.get("type") == "keyDown":
            received.append(str(params["text"]))
        return {}

    text = "Following up on our call about the Q3 renewal. " * 8
    started = time.monotonic()
    asyncio.run(type_text(slow_page, text, pace=KeyPace(budget=0.5)))

    assert "".join(received) == text
    assert time.monotonic() - started < 2.0


def test_typing_checks_the_field_before_every_space_and_every_few_keys() -> None:
    checked_at: list[int] = []

    async def page(_method: str, _params: dict[str, Any]) -> object:
        return {}

    async def still(typed: int) -> None:
        checked_at.append(typed)

    async def no_wait(_seconds: float) -> None:
        return None

    asyncio.run(type_text(page, "Hi Dana, thanks", sleep=no_wait, still=still))

    spaces = [at for at, character in enumerate("Hi Dana, thanks") if character == " "]
    assert checked_at[0] == 0
    assert set(spaces) <= set(checked_at)
    assert all(later - earlier <= 4 for earlier, later in itertools.pairwise(checked_at))


def test_typing_stops_where_its_check_says_so() -> None:
    received: list[str] = []

    async def page(method: str, params: dict[str, Any]) -> object:
        if params.get("type") == "keyDown":
            received.append(str(params["text"]))
        return {}

    async def focus_left(typed: int) -> None:
        if typed >= 3:
            raise NotAllowed("moved")

    async def no_wait(_seconds: float) -> None:
        return None

    with pytest.raises(NotAllowed):
        asyncio.run(type_text(page, "abc def", sleep=no_wait, still=focus_left))
    assert "".join(received) == "abc"


def test_a_long_note_arrives_whole_within_its_action(data_dir: Path, pages: str) -> None:
    note = ("Thanks for the time today, Dana. Here is what we agreed on the renewal. " * 36)[:2500]
    # The action's whole deadline is 25 s: an answer at all says the typing ended inside it.
    with service_on(data_dir, give_up_after=25) as service:
        page = open_page(service, f"{pages}/a-person-at-the-keys.html")
        typed = act(service, "type", ref=ref_of(page, "textbox", "Message"), text=note)

    value = cast(dict[str, object], typed["input"])
    assert value["matches"] is True, value


def test_typing_stops_when_the_focus_leaves_the_field(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/focus-moves.html")

    response = service.post(
        "/browser/type",
        json={**ASKER, "ref": ref_of(page, "textbox", "Note"), "text": "abc def ghi"},
    )

    assert response.status_code == 400, response.text
    assert "focus" in response.json()["error"].lower()
    snapshot = service.post("/browser/snapshot", json=ASKER).json()["snapshot"]
    assert "Pressed: 0" in snapshot, snapshot


def test_take_over_stops_a_long_typing_run_within_a_few_keys(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/a-person-at-the-keys.html")
    note = "Thanks for the time today, Dana. Here is what we agreed. " * 3
    with ThreadPoolExecutor() as pool:
        typing = pool.submit(
            service.post,
            "/browser/type",
            json={**ASKER, "ref": ref_of(page, "textbox", "Message"), "text": note},
        )
        time.sleep(1.5)
        started = time.monotonic()
        took = service.post("/screen/take-over", json={})
        waited = time.monotonic() - started
        typed = typing.result(timeout=30)

    assert took.status_code == 200, took.text
    assert typed.status_code == 409, typed.text
    assert waited < 3, f"Take over waited {waited:.1f} s for the typing to end"
    # Seen live in the re-review: told only that the user took over, Atlas said the box was empty
    # when it held 434 characters. It is told how far the typing got, as when the focus leaves.
    told = re.search(r"(\d+) of (\d+) characters typed", typed.json()["error"])
    assert told, typed.text
    assert 0 < int(told[1]) < len(note) == int(told[2])
    # Third review: Atlas then said only "interrupted partway"; the step asks it for the count.
    assert f"Tell the user {told[1]} of {told[2]} characters went in" in typed.json()["error"]


def test_keys_are_those_of_a_us_keyboard_and_other_characters_are_inserted() -> None:
    capital, question = us_key("A"), us_key("?")
    assert capital is not None and capital.shift
    assert question is not None and question.code == "Slash"
    assert us_key("é") is None
    assert us_key("\n") is None


def test_the_pointer_glides_and_ends_exactly_on_its_target() -> None:
    path = glide((10.0, 700.0), (640.0, 210.0), (1280.0, 800.0), random.Random(7))

    assert 8 <= len(path) <= 24
    assert path[-1] == (640.0, 210.0)
    assert len(set(path)) == len(path)


def test_a_first_glide_onto_a_target_near_the_pages_edge_stays_on_the_page() -> None:
    # A parked Send 40 px from the top: a site saw 4 of 8 moves when the glide's start or its
    # curve went above the page, where Chrome sends the page no pointer event (PR #283's CI).
    width, height = seen = (1920.0, 1200.0)
    for target, seed in itertools.product(
        [(518.5, 39.5), (12.0, 600.0), (1900.0, 1180.0), (1910.0, 8.0)], range(1000)
    ):
        rand = random.Random(seed)
        path = glide(resting_on(f"page {seed}", target, rand), target, seen, rand)

        off = [(x, y) for x, y in path if not (0 <= x < width and 0 <= y < height)]
        assert not off, f"{target}, seed {seed}: {len(off)} of {len(path)} moves off: {off}"
        assert len(set(path)) == len(path), f"{target}, seed {seed}: a move repeats: {path}"


def where_from(service: TestClient, pages: str, user_zone: str) -> dict[str, object]:
    response = service.post(
        "/browser/navigate",
        json={"url": f"{pages}/where-from.html", **ASKER},
        headers={ZONE: user_zone},
    )
    assert response.status_code == 200, response.json()
    answer: dict[str, object] = response.json()
    if "Asked in: unknown" in str(answer["snapshot"]):
        answer = act(service, "wait", text="Asked in: en", timeout=5)
    return answer


async def tokyo() -> Place:
    return Place("Asia/Tokyo", "JP")


async def nobody_knows() -> Place | None:
    return None


def test_from_the_cloud_the_browser_keeps_the_clock_and_languages_of_where_it_browses_from(
    data_dir: Path, pages: str
) -> None:
    with service_on(data_dir, give_up_after=25, cloud_exit=CloudExit(tokyo)) as service:
        page = where_from(service, pages, "America/Chicago")

    assert "Zone: Asia/Tokyo" in str(page["snapshot"])
    assert "Languages: en-JP,en" in str(page["snapshot"])
    assert "Asked in: en-JP,en;q=0.9" in str(page["snapshot"])
    assert page["time_zone"] == "Asia/Tokyo"


def test_through_the_users_mac_the_browser_keeps_the_users_own_clock(
    data_dir: Path, pages: str
) -> None:
    mac = local_proxy(Recorded("mac"))
    with service_on(data_dir, give_up_after=25, proxy=mac, cloud_exit=CloudExit(tokyo)) as service:
        page = where_from(service, pages, "Europe/London")

    assert "Zone: Europe/London" in str(page["snapshot"])
    assert "Languages: en-GB,en" in str(page["snapshot"])
    assert page["time_zone"] == "Europe/London"


def test_while_nobody_can_say_where_the_cloud_browses_from_the_users_clock_stays(
    data_dir: Path, pages: str
) -> None:
    with service_on(data_dir, give_up_after=25, cloud_exit=CloudExit(nobody_knows)) as service:
        page = where_from(service, pages, "America/Chicago")

    assert "Zone: America/Chicago" in str(page["snapshot"])
    assert "Languages: en-US,en" in str(page["snapshot"])


@contextlib.asynccontextmanager
async def stand_in(
    answer: Callable[[web.BaseRequest], Awaitable[web.StreamResponse]],
) -> AsyncGenerator[str]:
    """A local stand-in for a lookup service, answering every request by `answer`; its address."""
    server = web.Server(answer)
    runner = web.ServerRunner(server)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = cast(Any, site._server).sockets[0].getsockname()[1]  # pyright: ignore[reportPrivateUsage] - aiohttp names no bound port
    try:
        yield f"http://127.0.0.1:{port}/"
    finally:
        await runner.cleanup()


async def in_two_pieces(request: web.BaseRequest) -> web.StreamResponse:
    # A body the network delivers in two pieces, as any answer may arrive.
    response = web.StreamResponse()
    await response.prepare(request)
    await response.write(b'{"timezone": "Asia/To')
    await asyncio.sleep(0.2)
    await response.write(b'kyo", "country": "JP"}')
    await response.write_eof()
    return response


async def never_answers(_request: web.BaseRequest) -> web.StreamResponse:
    await asyncio.sleep(30)
    return web.Response()


async def from_frankfurt(_request: web.BaseRequest) -> web.StreamResponse:
    return web.json_response({"timezone": {"id": "Europe/Berlin"}, "country_code": "DE"})


def test_an_answer_that_arrives_in_pieces_is_read_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    async def look() -> Place | None:
        async with stand_in(in_two_pieces) as url:
            monkeypatch.setattr(browsing_place, "_PROVIDERS", ((url, ("timezone",), ("country",)),))
            return await browsing_place.look_up_own_address()

    assert asyncio.run(look()) == Place("Asia/Tokyo", "JP")


def test_a_first_service_that_never_answers_still_leaves_time_for_the_second(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def first_chrome_keeps() -> Place | None:
        async with stand_in(never_answers) as slow, stand_in(from_frankfurt) as quick:
            monkeypatch.setattr(
                browsing_place,
                "_PROVIDERS",
                (
                    (slow, ("timezone",), ("country",)),
                    (quick, ("timezone", "id"), ("country_code",)),
                ),
            )
            cloud = CloudExit()
            try:
                return await cloud.place()
            finally:
                await cloud.close()

    assert asyncio.run(first_chrome_keeps()) == Place("Europe/Berlin", "DE")


def test_a_lookup_under_way_holds_up_only_the_browser_starting_on_it(
    data_dir: Path, pages: str
) -> None:
    released = threading.Event()
    asked = 0

    async def look() -> Place | None:
        # The lookup as the service starts finds nothing; the next one waits until released.
        nonlocal asked
        asked += 1
        if asked == 1:
            return None
        await asyncio.to_thread(released.wait, 30)
        return Place("Asia/Tokyo", "JP")

    now = [0.0]
    cloud = CloudExit(look, wait=10.0, clock=lambda: now[0])
    first = {**ASKER, "task_id": "first-task", "epoch": 1}
    second = {**ASKER, "session_id": "s2", "task_id": "second-task", "epoch": 1}
    with service_on(data_dir, give_up_after=25, cloud_exit=cloud) as service:
        for owner in (first, second):
            assert service.post("/tasks/claim", json=owner).status_code == 200
        url = f"{pages}/where-from.html"
        opened = service.post("/browser/navigate", json={**first, "url": url})
        assert opened.status_code == 200, opened.text
        now[0] = 1000.0  # past the retry time: the second task's new browser looks again
        with ThreadPoolExecutor() as pool:
            starting = pool.submit(service.post, "/browser/navigate", json={**second, "url": url})
            while asked < 2:
                time.sleep(0.05)
            started = time.monotonic()
            read = service.post("/browser/snapshot", json=first)
            waited = time.monotonic() - started
            released.set()
            assert starting.result(timeout=30).status_code == 200

    assert read.status_code == 200, read.text
    assert waited < 5, f"the first task's read waited {waited:.1f} s on the second's lookup"


def test_after_the_route_changes_a_browser_takes_its_clock_once_its_run_is_over(
    data_dir: Path, pages: str
) -> None:
    proxy = local_proxy(Recorded("cloud"))
    later = {**ASKER, "session_id": "s2"}
    url = f"{pages}/where-from.html"
    with service_on(
        data_dir, give_up_after=25, proxy=proxy, cloud_exit=CloudExit(tokyo)
    ) as service:
        on_the_cloud = where_from(service, pages, "Europe/London")
        portal = cast(Any, service).portal
        portal.call(proxy.use, Recorded("mac"))
        # The run that was browsing carries on in the Chrome it has, on its page as it left it.
        mid_run = service.post("/browser/snapshot", json=ASKER, headers={ZONE: "Europe/London"})
        assert service.post("/browser/release", json=ASKER).status_code == 200
        next_run = service.post(
            "/browser/navigate", json={**later, "url": url}, headers={ZONE: "Europe/London"}
        )

    assert "Zone: Asia/Tokyo" in str(on_the_cloud["snapshot"])
    assert "Zone: Asia/Tokyo" in str(mid_run.json()["snapshot"])
    assert next_run.status_code == 200, next_run.text
    assert "Zone: Europe/London" in str(next_run.json()["snapshot"])
    assert next_run.json()["time_zone"] == "Europe/London"


def test_a_run_quiet_for_minutes_keeps_its_browser_after_the_route_changes(
    data_dir: Path, pages: str
) -> None:
    # Re-review of PR #261: a run that spent over two minutes on model calls lost its turn by
    # going quiet, and its next request after a route change restarted Chrome on its last page,
    # losing an unsaved form, its other tabs and its downloads.
    proxy = local_proxy(Recorded("cloud"))
    with service_on(
        data_dir, give_up_after=25, proxy=proxy, cloud_exit=CloudExit(tokyo), holder_quiet_after=1
    ) as service:
        where_from(service, pages, "Europe/London")
        cast(Any, service).portal.call(proxy.use, Recorded("mac"))
        time.sleep(1.5)  # the run thinks for longer than an unasked turn lasts
        same_run = service.post("/browser/snapshot", json=ASKER, headers={ZONE: "Europe/London"})

    assert same_run.status_code == 200, same_run.text
    assert "Zone: Asia/Tokyo" in str(same_run.json()["snapshot"])


def test_an_approval_meanwhile_leaves_the_run_its_browser_after_the_route_changes(
    data_dir: Path, pages: str
) -> None:
    # Third review of PR #261: the user's yes to a parked send took a turn of its own, which
    # made the run's next request count as a new run, so Chrome restarted mid-run.
    proxy = local_proxy(Recorded("cloud"))
    with service_on(
        data_dir, give_up_after=25, proxy=proxy, cloud_exit=CloudExit(tokyo), holder_quiet_after=1
    ) as service:
        where_from(service, pages, "Europe/London")
        cast(Any, service).portal.call(proxy.use, Recorded("mac"))
        time.sleep(1.5)  # the run waits on the user's yes for longer than an unasked turn lasts
        approved = service.post("/parked/send", json={"parked_id": "gone", "edits": {}})
        same_run = service.post("/browser/snapshot", json=ASKER, headers={ZONE: "Europe/London"})

    assert approved.status_code == 200, approved.text
    assert same_run.status_code == 200, same_run.text
    assert "Zone: Asia/Tokyo" in str(same_run.json()["snapshot"])


def test_a_download_under_way_keeps_its_browser_after_the_route_changes(
    data_dir: Path, pages: str, page_signal: str
) -> None:
    proxy = local_proxy(Recorded("cloud"))
    with service_on(
        data_dir, give_up_after=25, proxy=proxy, cloud_exit=CloudExit(tokyo)
    ) as service:
        opened = open_page(service, f"{pages}/slow-export.html?signal={page_signal}")
        act(service, "click", ref=ref_of(opened, "link", "Export once"))
        cast(Any, service).portal.call(proxy.use, Recorded("mac"))
        assert service.post("/browser/release", json=ASKER).status_code == 200
        next_run = service.post("/browser/snapshot", json={**ASKER, "session_id": "s2"})
        deadline = time.monotonic() + 15
        while True:
            [download] = service.post("/downloads/status", json=ASKER).json()["downloads"]
            if download["state"] != "progressing" or time.monotonic() > deadline:
                break
            time.sleep(0.2)

    assert next_run.status_code == 200, next_run.text
    assert download["state"] == "completed", download


def test_a_zone_is_placed_in_its_country_by_tzdatas_own_table() -> None:
    assert country_of("Asia/Kolkata") == "IN"
    assert country_of("Etc/UTC") is None
    assert Place().languages == ("en-US", "en")
