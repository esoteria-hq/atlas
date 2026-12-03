"""Login cards (docs/specs/2026-10-29-cloud-computer.md, Routines and logins): a routine's run that
meets a sign-in it can't pass with saved sign-ins leaves one card for that routine and site on
Approvals and finishes the rest of its work. The card's own sign-in work starts only when the user
acts on the card, then holds the Secure Form (or hands the user the Screen); a later run while it
is open reuses it, the user signing in from it clears it, and only the user's Dismiss holds off a
new one, for a day or until the routine changes. No run but the user's chat fills a Vault
secret."""

import json
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import script_browser_step
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

USERNAME = "dana@acme-widgets.example"
PASSWORD = "correct-horse-battery-9"
SIGN_IN = "https://app.acme-widgets.example/login"
INVOICES = "https://app.acme-widgets.example/invoices"
NEWS = "https://news.acme-widgets.example/"
SIGN_IN_PAGE = (
    "[4]<input type=email id=email />Email\n"
    "[5]<input type=password id=password />Password\n"
    "[6]<button />Sign in"
)
LOGIN_FORM: Json = {
    "origin": "https://app.acme-widgets.example",
    "reason": "Sign in to Acme",
    "login": True,
    "fields": [
        {"id": "username", "label": "Email", "kind": "username", "target": {"ref": 4}},
        {"id": "password", "label": "Password", "kind": "password", "target": {"ref": 5}},
    ],
}


def _signing_in(body: Json) -> bool:
    """A request of a login card's own sign-in work: the one kind of background run that may
    show the Secure Form."""
    return any(tool.get("name") == "RequestUserForm" for tool in body.get("tools", []))


@pytest.fixture(autouse=True)
def computer(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(SIGN_IN, title="Sign in to Acme", snapshot=SIGN_IN_PAGE)
    fake_cloud_computer.page(NEWS, title="Acme news", snapshot="[1]<h1 />Acme ships v2")


def _routine(rpc: Rpc) -> str:
    return rpc.call(
        "routine.save",
        {
            "name": "Acme morning",
            "instruction": "Download Acme's new invoices and read Acme's news",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC"},
        },
    )["routine"]["id"]


def _signed_out_run(fake_openai: FakeOpenAI, call: str) -> None:
    """A routine run that finds Acme's sign-in run out, leaves its login card and reads the news."""
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": INVOICES}, call_id=f"{call}-open"))
    fake_openai.reply(ToolCall("LeaveLoginCard", {"address": SIGN_IN}, call_id=call))
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": NEWS}, call_id=f"{call}-news"))
    fake_openai.reply("Acme shipped v2. The invoices wait for the Acme sign-in.")


def _asks_for_the_login(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply(ToolCall("OpenUrl", {"url": SIGN_IN}), when=_signing_in)
    fake_openai.reply(ToolCall("RequestUserForm", LOGIN_FORM), when=_signing_in)


def _until(check: Callable[[], object], what: str) -> Any:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        if found := check():
            return found
        time.sleep(0.02)
    raise AssertionError(f"{what} never happened.")


def _status(rpc: Rpc, task_id: str) -> str:
    task = next(
        t for t in rpc.call("task.list", {"task_id": task_id})["tasks"] if t["id"] == task_id
    )
    return str(task["status"])


def _login_cards(rpc: Rpc) -> list[Json]:
    return [
        card
        for card in rpc.call("execution.list")["cards"]
        if card["origin"]["id"].startswith("login:")
    ]


def _waiting_form(rpc: Rpc) -> Json | None:
    cards = _login_cards(rpc)
    forms = [form for card in cards for form in card["secure_forms"] if form["state"] == "waiting"]
    return forms[0] if forms else None


def _card_needing_the_user(rpc: Rpc) -> Json:
    return _until(
        lambda: next((card for card in _login_cards(rpc) if card["needs_you"]), None),
        "the login card needing the user",
    )


def _open_the_card(rpc: Rpc) -> Json:
    """The user acts on the login card: its Continue starts the card's sign-in work."""
    card = _card_needing_the_user(rpc)
    assert rpc.call("task.continue", {"task_id": card["id"]})["accepted"]
    return card


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    for request in reversed(fake_openai.requests):
        for item in conversation(request):
            if item["type"] == "function_call_output" and item["call_id"] == call_id:
                return json.loads(item["output"])
    raise AssertionError(f"No output for {call_id}.")


def test_a_routine_run_on_a_signed_out_site_finishes_its_other_steps_and_leaves_one_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    routine = _routine(rpc)
    _signed_out_run(fake_openai, "left")
    _asks_for_the_login(fake_openai)

    task_id = rpc.call("routine.run", {"routine_id": routine})["task_id"]
    _until(lambda: _status(rpc, task_id) == "completed", "the routine run finishing")
    _open_the_card(rpc)
    form = _until(lambda: _waiting_form(rpc), "the login card's Secure Form")

    assert "Approvals" in _output(fake_openai, "left")["message"]
    news = [r for r in fake_cloud_computer.requests if r.body.get("url") == NEWS]
    assert news, _output(fake_openai, "left-news")
    [card] = _login_cards(rpc)
    assert card["title"] == "Sign in to app.acme-widgets.example for Acme morning"
    assert card["needs_you"] is True
    assert (form["reason"], form["login"]) == ("Sign in to Acme", True)


def test_a_second_run_while_the_card_is_open_leaves_no_other(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = _routine(rpc)
    _signed_out_run(fake_openai, "first")
    _asks_for_the_login(fake_openai)
    first = rpc.call("routine.run", {"routine_id": routine})["task_id"]
    _until(lambda: _status(rpc, first) == "completed", "the first run finishing")
    _open_the_card(rpc)
    _until(lambda: _waiting_form(rpc), "the login card's Secure Form")
    asked = sum(_signing_in(request) for request in fake_openai.requests)

    _signed_out_run(fake_openai, "again")
    second = rpc.call("routine.run", {"routine_id": routine})["task_id"]
    _until(lambda: _status(rpc, second) == "completed", "the second run finishing")

    assert "already on Approvals" in _output(fake_openai, "again")["message"]
    assert (
        _output(fake_openai, "again")["login_card"] == _output(fake_openai, "first")["login_card"]
    )
    assert len(_login_cards(rpc)) == 1
    assert sum(_signing_in(request) for request in fake_openai.requests) == asked


def _left_a_card(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    """A routine whose run left its login card, now waiting on the user: the routine's id."""
    routine = _routine(rpc)
    _signed_out_run(fake_openai, "left")
    _asks_for_the_login(fake_openai)
    task_id = rpc.call("routine.run", {"routine_id": routine})["task_id"]
    _until(lambda: _status(rpc, task_id) == "completed", "the routine run finishing")
    _open_the_card(rpc)
    return routine


def test_signing_in_with_the_cards_secure_form_clears_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    routine = _left_a_card(fake_openai, rpc)
    form = _until(lambda: _waiting_form(rpc), "the login card's Secure Form")
    [card] = _login_cards(rpc)
    fake_openai.reply(ToolCall("ClickElement", {"ref": 6}), when=_signing_in)
    fake_openai.reply(ToolCall("ReportSignedIn", {}), when=_signing_in)
    fake_openai.reply("Signed in to Acme.", when=_signing_in)

    rpc.call(
        "secure_form.submit",
        {
            "form_id": form["id"],
            "values": {"username": USERNAME, "password": PASSWORD},
            "saving": "once",
        },
    )
    _until(lambda: _status(rpc, card["id"]) == "completed", "the sign-in finishing")
    _until(lambda: not _login_cards(rpc), "the login card leaving Approvals")

    fills = [r.body for r in fake_cloud_computer.requests if r.path == "/browser/fill-private"]
    assert [field["value"] for field in fills[0]["fields"]] == [USERNAME, PASSWORD]
    assert PASSWORD not in json.dumps(fake_openai.requests)
    # Signed in, the routine's next run that finds the site signed out again leaves a new card.
    _signed_out_run(fake_openai, "later")
    _asks_for_the_login(fake_openai)
    later = rpc.call("routine.run", {"routine_id": routine})["task_id"]
    _until(lambda: _status(rpc, later) == "completed", "the later run finishing")
    assert _output(fake_openai, "later")["login_card"] != card["id"]


def test_a_sign_in_that_finishes_without_signing_in_keeps_the_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _left_a_card(fake_openai, rpc)
    form = _until(lambda: _waiting_form(rpc), "the login card's Secure Form")
    [card] = _login_cards(rpc)
    fake_openai.reply(ToolCall("ClickElement", {"ref": 6}), when=_signing_in)
    fake_openai.reply(
        "Acme says the password is wrong, so the user isn't signed in.", when=_signing_in
    )

    rpc.call(
        "secure_form.submit",
        {
            "form_id": form["id"],
            "values": {"username": USERNAME, "password": "wrong-one"},
            "saving": "once",
        },
    )
    _until(lambda: _status(rpc, card["id"]) == "completed", "the sign-in finishing")
    time.sleep(0.5)  # a few passes of the engine's upkeep, which clears a signed-in card

    assert [each["id"] for each in _login_cards(rpc)] == [card["id"]]


def test_dismissing_the_cards_secure_form_is_the_cards_dismiss(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = _left_a_card(fake_openai, rpc)
    form = _until(lambda: _waiting_form(rpc), "the login card's Secure Form")
    [card] = _login_cards(rpc)
    fake_openai.reply("The user dismissed the sign-in form.", when=_signing_in)

    rpc.call("secure_form.dismiss", {"form_id": form["id"]})
    _until(lambda: _status(rpc, card["id"]) == "completed", "the sign-in finishing")
    _until(lambda: not _login_cards(rpc), "the login card leaving Approvals")
    later = _run_again(fake_openai, rpc, routine, "later")

    assert "dismissed" in later["message"]
    assert later["login_card"] == card["id"]
    assert not _login_cards(rpc)


def test_taking_over_from_the_card_and_handing_back_clears_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = _routine(rpc)
    _signed_out_run(fake_openai, "left")
    fake_openai.reply(ToolCall("OpenUrl", {"url": SIGN_IN}), when=_signing_in)
    fake_openai.reply(
        ToolCall("RequestTakeOver", {"reason": "Sign in to Acme", "purpose": "sign-in"}),
        when=_signing_in,
    )
    task_id = rpc.call("routine.run", {"routine_id": routine})["task_id"]
    _until(lambda: _status(rpc, task_id) == "completed", "the routine run finishing")
    card = _open_the_card(rpc)
    _until(lambda: any(_signing_in(r) for r in fake_openai.requests), "the sign-in run")
    _until(lambda: _status(rpc, card["id"]) == "waiting", "the sign-in waiting on the user")
    fake_openai.reply(ToolCall("ReadPageElements", {}), when=_signing_in)
    fake_openai.reply(ToolCall("ReportSignedIn", {}), when=_signing_in)
    fake_openai.reply("Signed in to Acme.", when=_signing_in)

    session = card["task"]["session_id"]
    rpc.call("screen.take_over", {"session_id": session, "task_id": card["id"]})
    rpc.call(
        "screen.hand_back",
        {"session_id": session, "task_id": card["id"], "continue_session": True},
    )
    _until(lambda: _status(rpc, card["id"]) == "completed", "the sign-in finishing")
    _until(lambda: not _login_cards(rpc), "the login card leaving Approvals")


def test_a_routine_run_doesnt_wait_on_a_sign_in_it_hands_over(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = _routine(rpc)
    fake_openai.reply(ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="open"))
    fake_openai.reply(
        ToolCall(
            "RequestTakeOver",
            {"reason": "Sign in to Acme", "purpose": "sign-in"},
            call_id="hand-over",
        )
    )
    fake_openai.reply("Read the news instead.")

    task_id = rpc.call("routine.run", {"routine_id": routine})["task_id"]
    _until(lambda: _status(rpc, task_id) == "completed", "the routine run finishing")

    assert "LeaveLoginCard" in _output(fake_openai, "hand-over")["error"]


def test_the_cards_sign_in_starts_only_when_the_user_acts_on_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """Left by the run, the card waits on the user without opening the sign-in page: once they
    act on it, its run opens the page and checks the form's fields against the page then."""
    routine = _routine(rpc)
    _signed_out_run(fake_openai, "left")
    _asks_for_the_login(fake_openai)
    task_id = rpc.call("routine.run", {"routine_id": routine})["task_id"]
    _until(lambda: _status(rpc, task_id) == "completed", "the routine run finishing")

    card = _card_needing_the_user(rpc)
    time.sleep(0.5)  # a few passes of the engine's upkeep, which would start ready work
    assert not any(_signing_in(request) for request in fake_openai.requests)
    assert not [r for r in fake_cloud_computer.requests if r.body.get("url") == SIGN_IN]
    assert card["secure_forms"] == []
    assert "sign in" in (card["communication"] or "")

    _open_the_card(rpc)
    _until(lambda: _waiting_form(rpc), "the login card's Secure Form")

    paths = [r.path for r in fake_cloud_computer.requests]
    opened = [i for i, r in enumerate(fake_cloud_computer.requests) if r.body.get("url") == SIGN_IN]
    assert opened and paths.index("/browser/fill-private/preflight") > opened[0]


def _dismiss(rpc: Rpc, card_id: str) -> None:
    assert rpc.call("execution.attention", {"task_id": card_id, "action": "dismiss"})["accepted"]


def _run_again(fake_openai: FakeOpenAI, rpc: Rpc, routine: str, call: str) -> Json:
    """Another run of the routine that finds the sign-in run out: what LeaveLoginCard said."""
    _signed_out_run(fake_openai, call)
    task_id = rpc.call("routine.run", {"routine_id": routine})["task_id"]
    _until(lambda: _status(rpc, task_id) == "completed", f"the {call} run finishing")
    return _output(fake_openai, call)


def test_a_stop_of_the_cards_work_isnt_a_dismiss(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    routine = _routine(rpc)
    first = _run_again(fake_openai, rpc, routine, "first")
    rpc.call("task.stop", {"task_id": first["login_card"]})
    _until(lambda: _status(rpc, first["login_card"]) == "stopped", "the card's work stopping")

    later = _run_again(fake_openai, rpc, routine, "later")

    assert "Left a login card" in later["message"]
    assert later["login_card"] != first["login_card"]


def test_a_dismissed_card_holds_off_a_new_one_for_a_day(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    routine = _routine(rpc)
    first = _run_again(fake_openai, rpc, routine, "first")
    _dismiss(rpc, first["login_card"])

    held_off = _run_again(fake_openai, rpc, routine, "soon")
    clock.now += timedelta(hours=25)
    later = _run_again(fake_openai, rpc, routine, "later")

    assert "dismissed" in held_off["message"]
    assert held_off["login_card"] == first["login_card"]
    assert "Left a login card" in later["message"]
    assert later["login_card"] != first["login_card"]
    assert [card["id"] for card in _login_cards(rpc)] == [later["login_card"]]


def test_a_changed_routine_leaves_a_new_card_after_a_dismiss(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = _routine(rpc)
    first = _run_again(fake_openai, rpc, routine, "first")
    _dismiss(rpc, first["login_card"])
    rpc.call(
        "routine.save",
        {
            "id": routine,
            "name": "Acme morning",
            "instruction": "Download Acme's new invoices and credit notes",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC"},
        },
    )

    later = _run_again(fake_openai, rpc, routine, "later")

    assert "Left a login card" in later["message"]
    assert later["login_card"] != first["login_card"]
