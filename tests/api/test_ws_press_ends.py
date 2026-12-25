"""Everything a press on a Mac asked for ends with it, however it ends and whoever is told."""

from contextlib import ExitStack

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_ws_approvals import card_of, decide
from tests.api.test_ws_checkbox_pair import click_card
from tests.api.test_ws_compose import connect_microsoft
from tests.api.test_ws_compose_computer import PRESS as SCREEN_PRESS
from tests.api.test_ws_compose_picture import PICTURE
from tests.api.test_ws_named_controls import BEFORE, request_grant, state
from tests.api.test_ws_user_computer_use_subagent import NOTES, STATE
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import blocked, review
from tests.fakes.side_calls import is_auto_review_call, is_side_call, is_vision_call
from tests.waits import until

LOOK: Json = {
    "observation_id": "seen",
    "image": PICTURE,
    "width": 140,
    "height": 90,
    "screen_bounds": {"x": 0, "y": 0, "width": 1400, "height": 900},
    "scale": 0.1,
    "excluded_rects": [],
}


@pytest.fixture
def app_options() -> Json:
    return {"look_every": 0.01}


def _model(fake_openai: FakeOpenAI) -> None:
    fake_openai.fallback_reply("[to read]\nMODEL", when=lambda body: not is_side_call(body))


def _card(rpc: Rpc, card: Json) -> Json:
    recent = rpc.call("approval.list", {"include_recent": True})["cards"]
    return next(each for each in recent if each["id"] == card["id"])


def _started(ask: Json) -> Json:
    assert ask["method"] == "screen.lease_start"
    lease = ask["params"]["lease_id"]
    return {"lease_id": lease, "active": True, "suspended": False, "expires_at": 9999.0}


@pytest.mark.parametrize(
    "words",
    [
        "Turn the button feedback and switch feedback into two bullet points",
        "Select the best button colour and tell Sam to switch to it",
        "Click the Next button and then the Finish button",
        "Don't use button or switch in the copy, and then shorten the button label",
    ],
)
@pytest.mark.parametrize("control", [True, False])
def test_words_about_controls_are_an_ordinary_press(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, words: str, control: bool
) -> None:
    _model(fake_openai)
    with mac_on_the_line(client, *(["mac_apps"] if control else []), device_id="here") as mac:
        rpc.call("compose.submit", {**SCREEN_PRESS, "instruction": words})
        assert rpc.events_until_complete()[-1]["payload"]["text"] == "MODEL"
        assert mac.asks_nothing_for(0.05)


@pytest.mark.parametrize(
    "words",
    [
        "Check the A checkbox and check the B checkbox",
        "Don't check the Dark theme checkbox.",
    ],
)
def test_nobody_is_held_back_from_what_they_cannot_do(
    rpc: Rpc, fake_openai: FakeOpenAI, words: str
) -> None:
    _model(fake_openai)
    rpc.call("compose.submit", {"instruction": words, "screen": {"app": "Mail"}})
    assert rpc.events_until_complete()[-1]["payload"]["text"] == "MODEL"


@pytest.mark.parametrize("how", ["unreadable press", "release"])
@pytest.mark.parametrize("kind", ["app", "named click", "chosen click", "screen"])
def test_nothing_a_press_left_waiting_can_be_allowed_once_it_ended(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
    how: str,
    kind: str,
) -> None:
    monkeypatch.setenv("ATLAS_VOICE_CONFIRM_NAMED_CLICKS", "1")
    connectors = ("mac_apps", "mac_screen_control")
    with (
        mac_on_the_line(client, *connectors, device_id="here") as mac,
        ExitStack() as sockets,
    ):
        pill = Rpc(sockets.enter_context(client.websocket_connect("/ws")))
        if kind == "app":
            waiting = request_grant(mac, pill)
        elif kind == "named click":
            state(mac, pill, BEFORE)
            waiting = click_card(mac, pill, "Dark theme", "before")
        elif kind == "screen":
            fake_openai.reply(ToolCall("LookAtComputerScreen", {}, call_id="look"))
            pill.call("compose.submit", SCREEN_PRESS)
            waiting = card_of(pill.events_until_complete())
            assert waiting["kind"] == "screen_control.lease"
        else:
            review(fake_openai, blocked("Check with the user.", None))
            aim = {"pid": 412, "element": 6, "snapshot": "s1"}
            fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"))
            fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="ask"))
            fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="read"))
            fake_openai.reply(ToolCall("ClickInComputerApp", aim, call_id="click"))
            pill.call("compose.submit", SCREEN_PRESS)
            mac.answer(mac.next_ask(), {"apps": [{**NOTES, "hidden": False}]})
            decide(pill, card_of(pill.events_until_complete()), "approve")
            mac.answer(mac.next_ask(), STATE)
            waiting = card_of(pill.events_until_complete())
            assert waiting["kind"] == "auto_review.action"
        _model(fake_openai)
        if how == "release":
            assert pill.call("compose.release", {"request_key": "lock"}) == {"released": True}
            assert pill.call("compose.release", {"request_key": "sleep"}) == {"released": False}
            why = "This Mac was locked, asleep or signed out, or Atlas restarted there, first."
        else:
            press = {"instruction": "Never mind, what is this?", "screen": {"app": "Mail"}}
            pill.call("compose.submit", press)
            assert pill.events_until_complete()[-1]["payload"]["text"] == "MODEL"
            why = "You started another request before answering this one."
        gone = _card(rpc, waiting)
        assert (gone["status"], gone["lifecycle"]["problem"]) == ("dismissed", why)
        with pytest.raises(RpcError):
            decide(rpc, waiting, "approve")
        assert mac.asks_nothing_for(0.1)


@pytest.mark.parametrize("how", ["release", "unreadable press"])
def test_an_email_the_press_also_drafted_can_still_be_sent(
    client: TestClient,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_microsoft: FakeMicrosoft,
    how: str,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, "rowan@contoso.com")
    send = {"to": ["priya@acme.com"], "subject": "Thursday", "body": "Thursday at 3 works."}
    fake_openai.reply(
        ToolCall("email_send", send, call_id="send"),
        ToolCall("ListComputerApps", {}, call_id="list"),
    )
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="read"))
    _model(fake_openai)
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        words = "Email Priya that Thursday at 3 works, then open the Acme note here"
        rpc.call("compose.submit", {**SCREEN_PRESS, "instruction": words})
        mac.answer(mac.next_ask(), {"apps": [{**NOTES, "hidden": False}]})
        rpc.events_until_complete()
        cards = {card["kind"]: card for card in rpc.call("approval.list")["cards"]}
        permission = cards.pop("mac_app.use")
        [email] = cards.values()
        if how == "release":
            rpc.call("compose.release")
        else:
            rpc.call("compose.submit", {"instruction": "What is this?", "screen": {"app": "Mail"}})
            rpc.events_until_complete()
        assert _card(rpc, permission)["status"] == "dismissed"
        with pytest.raises(RpcError):
            decide(rpc, permission, "approve")
        assert _card(rpc, email)["status"] == "pending"
        decide(rpc, email, "approve")
        until(lambda: _card(rpc, email)["status"] == "sent")
        assert mac.asks_nothing_for(0.05)


def test_a_click_that_may_have_landed_is_never_offered_again(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    review(fake_openai, blocked("Check with the user.", None))
    aim = {"pid": 412, "element": 6, "snapshot": "s1"}
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"))
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="ask"))
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="read"))
    fake_openai.reply(ToolCall("ClickInComputerApp", aim, call_id="click"))
    _model(fake_openai)
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        rpc.call("compose.submit", SCREEN_PRESS)
        mac.answer(mac.next_ask(), {"apps": [{**NOTES, "hidden": False}]})
        decide(rpc, card_of(rpc.events_until_complete()), "approve")
        mac.answer(mac.next_ask(), STATE)
        held = card_of(rpc.events_until_complete())
        decide(rpc, held, "approve")
        click = mac.next_ask()
        assert click["method"] == "apps.click" and click["params"]["tell_unconfirmed"] is True
        mac.refuse(click, "unconfirmed", "The app may have taken that press.")
        until(lambda: _card(rpc, held)["status"] == "unknown")
        with pytest.raises(RpcError):
            decide(rpc, held, "try_again")
        assert mac.asks_nothing_for(0.3)


@pytest.mark.parametrize("how", ["stop", "another press", "no answer"])
def test_screen_control_that_starts_after_its_press_ended_is_given_back(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, how: str
) -> None:
    fake_openai.reply(ToolCall("LookAtComputerScreen", {}, call_id="look"))
    with mac_on_the_line(client, "mac_screen_control", device_id="here") as mac:
        press = rpc.call("compose.submit", SCREEN_PRESS)
        grant = card_of(rpc.events_until_complete())
        _model(fake_openai)
        decide(rpc, grant, "approve")
        start = mac.next_ask()
        answer = _started(start)
        if how == "stop":
            latest = {"session_id": press["session_id"], "latest": True}
            [task] = rpc.call("task.list", latest)["tasks"]
            rpc.call("task.stop", {"task_id": task["id"]})
        elif how == "another press":
            rpc.call("compose.submit", {**SCREEN_PRESS, "instruction": "What is this thing for?"})
            rpc.events_until_complete()
        else:
            answer["active"] = False
        mac.answer(start, answer)
        end = mac.next_ask()
        assert end["method"] == "screen.lease_end"
        assert end["params"]["lease_id"] == answer["lease_id"]
        mac.answer(end, {"lease_id": answer["lease_id"], "ended": True})
        assert mac.asks_nothing_for(0.1)


def test_each_macs_screen_control_ends_with_its_own_press(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(ToolCall("LookAtComputerScreen", {}, call_id="look"))
    with (
        mac_on_the_line(client, "mac_screen_control", device_id="here") as mac,
        mac_on_the_line(client, "mac_screen_control", device_id="other") as other,
    ):
        rpc.call("compose.submit", SCREEN_PRESS)
        grant = card_of(rpc.events_until_complete())
        fake_openai.reply("[to read]\nOTHER")
        later = {**SCREEN_PRESS, "device_id": "other", "instruction": "What is this thing for?"}
        rpc.call("compose.submit", later)
        assert rpc.events_until_complete()[-1]["payload"]["text"] == "OTHER"
        fake_openai.reply(ToolCall("LookAtComputerScreen", {}, call_id="again"))
        fake_openai.reply("[to read]\nDONE")
        fake_openai.fallback_reply("A window.", when=is_vision_call)
        decide(rpc, grant, "approve")
        start = mac.next_ask()
        mac.answer(start, _started(start))
        mac.answer(mac.next_ask(), LOOK)
        assert rpc.events_until_complete()[-1]["payload"]["text"] == "DONE"
        end = mac.next_ask()
        assert end["method"] == "screen.lease_end"
        assert end["params"]["lease_id"] == start["params"]["lease_id"]
        assert other.asks_nothing_for(0.05)


@pytest.mark.parametrize("code", ["failed", "a code from a newer app"])
def test_a_run_looks_and_carries_on_after_a_press_it_cannot_confirm(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, code: str
) -> None:
    aim = {"pid": 412, "element": 6, "snapshot": "s1"}
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"))
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="ask"))
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="read"))
    fake_openai.reply(ToolCall("ClickInComputerApp", aim, call_id="click"))
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="look"))
    _model(fake_openai)
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        rpc.call("compose.submit", SCREEN_PRESS)
        mac.answer(mac.next_ask(), {"apps": [{**NOTES, "hidden": False}]})
        decide(rpc, card_of(rpc.events_until_complete()), "approve")
        mac.answer(mac.next_ask(), STATE)
        click = mac.next_ask()
        # Nobody is offered this click again, so an app of any age answers as it always did.
        assert click["method"] == "apps.click" and not click["params"].get("tell_unconfirmed")
        mac.refuse(click, code, "It may have been done: look before trying again.")
        look = mac.next_ask()
        assert look["method"] == "apps.state"
        mac.answer(look, {**STATE, "snapshot": "s2"})
        assert rpc.events_until_complete()[-1]["payload"]["text"] == "MODEL"


def test_a_spoken_click_that_may_have_landed_says_so(client: TestClient, rpc: Rpc) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        state(mac, rpc, BEFORE)
        click = mac.next_ask()
        assert click["method"] == "apps.click" and not click["params"].get("tell_unconfirmed")
        mac.refuse(click, "failed", "It may have been done: look before trying again.")
        said = rpc.events_until_complete()[-1]["payload"]["text"]
        assert said == "I couldn’t verify that control. Check the app before trying again."
        assert mac.asks_nothing_for(0.1)


def test_a_spoken_click_whose_review_failed_says_nothing_was_pressed(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.fail(401, when=is_auto_review_call)
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        state(mac, rpc, BEFORE)
        events = rpc.events_until_complete()
        said = events[-1]["payload"]["text"]
        assert said == "Atlas couldn’t check that action first, so it did nothing. Try again."
        assert mac.asks_nothing_for(0.1)
    assert not rpc.call("approval.list")["cards"]
