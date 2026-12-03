"""A website send is parked for the user's yes and checked again before its click; a plain click,
key press or pixel click that would press a button reading as a send is refused, pointing to
ProposeElementClick (docs/adr/2026-10-10-a-browser-send-is-parked-until-the-rep-approves.md)."""

import base64
import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.keys import hash_of
from tests.conftest import ASKER, KEY, apply_page_change, service_on
from tests.page_view import ref

type Json = dict[str, object]


def filled(service: TestClient, pages: str, query: str = "") -> tuple[Json, int]:
    """The InMail page with its subject and message typed; the page and its Send button's number."""
    page = service.post(
        "/browser/navigate", json={"url": f"{pages}/inmail.html{query}", **ASKER}
    ).json()
    snapshot = str(page["snapshot"])
    subject = ref(snapshot, "textbox", "Subject")
    body = ref(snapshot, "textbox", "Message")
    send = ref(snapshot, "button", "Send")
    service.post("/browser/type", json={"ref": subject, "text": "Q3 numbers", **ASKER})
    page = service.post(
        "/browser/type", json={"ref": body, "text": "Hi Priya, the numbers are in.", **ASKER}
    ).json()
    return page, send


def park(service: TestClient, send: int) -> Json:
    response = service.post("/browser/park", json={"ref": send, **ASKER})
    assert response.status_code == 200, response.json()
    return response.json()


def send_parked(service: TestClient, parked: Json, edits: Json | None = None) -> Json:
    """The rep approves: the run that parked it has ended (it let go of the browser), then the
    parked page is sent."""
    service.post("/browser/release", json=ASKER)
    response = service.post(
        "/parked/send", json={"parked_id": parked["parked_id"], "edits": edits or {}}
    )
    assert response.status_code == 200, response.json()
    return response.json()


def test_parking_records_the_pages_words_and_a_picture_and_sends_nothing(
    service: TestClient, pages: str
) -> None:
    _, send = filled(service, pages)

    parked = park(service, send)

    assert parked["title"] == "Message Priya Rao"
    assert parked["button"] == "Send"
    assert parked["fields"] == [
        {"label": "Subject", "value": "Q3 numbers", "one_line": True},
        {"label": "Message", "value": "Hi Priya, the numbers are in.", "one_line": False},
    ]
    assert base64.b64decode(str(parked["picture"]))[:3] == b"\xff\xd8\xff"
    tabs = service.post("/browser/tabs", json={"action": "list", **ASKER}).json()["tabs"]
    assert "Not sent" not in str(parked)  # parking clicked nothing
    assert len(tabs) >= 2  # Atlas carries on in a fresh tab; the parked one is left alone


def test_on_approve_the_page_is_checked_then_sent(service: TestClient, pages: str) -> None:
    _, send = filled(service, pages)
    parked = park(service, send)

    outcome = send_parked(service, parked)

    assert outcome == {"outcome": "sent", "detail": "Clicked Send on Message Priya Rao."}


def test_the_pointer_glides_onto_a_parked_send_before_its_click(
    service: TestClient, pages: str
) -> None:
    _, send = filled(service, pages)
    parked = park(service, send)

    send_parked(service, parked)

    snapshot = str(service.post("/browser/snapshot", json=ASKER).json()["snapshot"])
    moves = re.search(r"(\d+) pointer moves before Send, trusted true", snapshot)
    assert moves, snapshot
    assert int(moves[1]) >= 8


def test_a_page_that_changes_as_the_pointer_reaches_send_is_not_sent(
    service: TestClient, pages: str
) -> None:
    _, send = filled(service, pages, "?hoverchanges")
    parked = park(service, send)

    outcome = send_parked(service, parked)

    assert outcome["outcome"] == "changed", outcome
    assert what_was_sent(service, pages) == "Not sent"


def test_a_menu_the_pointer_opens_over_send_is_never_pressed_for_it(
    service: TestClient, pages: str
) -> None:
    # Re-review of PR #261: the glide's path opened a menu whose "Discard draft" lay over Send,
    # the click pressed that, and the answer was "sent".
    _, send = filled(service, pages, "?hovercovers")
    parked = park(service, send)

    outcome = send_parked(service, parked)

    assert outcome["outcome"] == "changed", outcome
    assert what_was_sent(service, pages) == "Not sent"


def test_a_page_that_stops_answering_before_send_is_clicked_is_not_sent(
    tmp_path: Path, pages: str
) -> None:
    # Re-review of PR #261: a timeout while the pointer glided onto Send answered "Atlas clicked
    # Send, but the page never settled", though nothing was clicked.
    with service_on(tmp_path, give_up_after=8) as short:
        _, send = filled(short, pages, "?hoverhangs")
        parked = park(short, send)

        outcome = send_parked(short, parked)

        assert outcome["outcome"] == "changed", outcome
        assert "nothing was sent" in str(outcome["detail"])
        assert what_was_sent(short, pages) == "Not sent"


@pytest.mark.parametrize("delay_ms", [80, 150])
def test_a_menu_that_opens_a_moment_after_the_pointer_rests_on_send_is_never_pressed(
    service: TestClient, pages: str, delay_ms: int
) -> None:
    # Third review of PR #261: a hover menu opening 80 ms after the pointer reached Send covered
    # it before the click went, which pressed "Discard draft" and answered "sent".
    _, send = filled(service, pages, f"?hoverdelay={delay_ms}")
    parked = park(service, send)

    outcome = send_parked(service, parked)

    assert outcome["outcome"] == "changed", outcome
    assert what_was_sent(service, pages) == "Not sent"


def test_after_a_send_that_changed_the_task_carries_on_in_a_tab_in_front(
    service: TestClient, pages: str
) -> None:
    # Third review of PR #261: the parked page stayed in front, and the task's next page ran
    # behind it, throttled, until a hover ran out of time.
    _, send = filled(service, pages, "?hovercovers")
    parked = park(service, send)
    assert send_parked(service, parked)["outcome"] == "changed"

    page = service.post(
        "/browser/navigate", json={"url": f"{pages}/tab-shown.html", **ASKER}
    ).json()

    assert "This tab is visible" in str(page["snapshot"]), page["snapshot"]


def test_a_page_that_fails_its_first_check_keeps_its_draft(
    service_with_pages_behind_running: TestClient, pages: str, page_signal: str
) -> None:
    service = service_with_pages_behind_running
    # Third review of PR #261: a failure reading the fields before the pointer moved closed the
    # parked page, and the user's draft with it.
    _, send = filled(service, pages, f"?readfails&change={page_signal}")
    parked = park(service, send)
    apply_page_change(pages, page_signal)

    outcome = send_parked(service, parked)

    assert outcome["outcome"] == "changed", outcome
    tabs = service.post("/browser/tabs", json={"action": "list", **ASKER}).json()["tabs"]
    assert any("readfails" in tab["url"] for tab in tabs), tabs
    assert what_was_sent(service, pages) == "Not sent"


def test_after_the_send_the_page_it_led_to_is_in_front_for_atlas_to_check(
    service: TestClient, pages: str
) -> None:
    # Sweep prompt E07, 2026-10-21: after the user's yes the tab was closed, so Atlas read a
    # blank page and had to ask the user whether the upload worked.
    _, send = filled(service, pages)
    parked = park(service, send)

    send_parked(service, parked)

    page = service.post("/browser/snapshot", json=ASKER).json()
    assert page["url"].startswith(f"{pages}/inmail.html")
    assert page["title"] == "Message Priya Rao"


def what_was_sent(service: TestClient, pages: str) -> str:
    """What the InMail page's last send sent, read in another tab of the site."""
    page = service.post(
        "/browser/navigate", json={"url": f"{pages}/inmail.html?show", **ASKER}
    ).json()
    found = re.search(r"(Sent: [^\n]*|Not sent)", str(page["snapshot"]))
    assert found, page["snapshot"]
    return found.group(1)


def test_the_reps_words_are_typed_in_checked_and_sent(service: TestClient, pages: str) -> None:
    _, send = filled(service, pages)
    parked = park(service, send)

    outcome = send_parked(service, parked, {"Message": "Hi Priya, numbers attached."})

    assert outcome["outcome"] == "sent"
    assert what_was_sent(service, pages) == "Sent: Q3 numbers / Hi Priya, numbers attached."


def test_an_edit_the_page_wont_take_sends_nothing(
    service_with_pages_behind_running: TestClient, pages: str, page_signal: str
) -> None:
    service = service_with_pages_behind_running
    _, send = filled(service, pages, f"?removes&change={page_signal}")
    parked = park(service, send)
    apply_page_change(pages, page_signal)

    outcome = send_parked(service, parked, {"Message": "Hi Priya, numbers attached."})

    assert outcome == {
        "outcome": "changed",
        "detail": "The page changed after Atlas filled it (Message isn't on it any more)",
    }
    assert what_was_sent(service, pages) == "Not sent"


def test_an_edit_with_a_line_break_goes_in_as_words_never_as_an_enter_that_sends(
    service: TestClient, pages: str
) -> None:
    _, send = filled(service, pages, "?entersends")
    parked = park(service, send)

    outcome = send_parked(service, parked, {"Message": "Hi Priya,\nthe numbers are in."})

    assert outcome["outcome"] == "sent"
    assert what_was_sent(service, pages).startswith("Sent: Q3 numbers / Hi Priya,")
    early = service.post(
        "/browser/navigate", json={"url": f"{pages}/inmail.html?early", **ASKER}
    ).json()
    assert "Not early" in str(early["snapshot"])


def test_a_line_break_in_a_one_line_field_sends_nothing(service: TestClient, pages: str) -> None:
    _, send = filled(service, pages)
    parked = park(service, send)

    outcome = send_parked(service, parked, {"Subject": "Q3\nnumbers"})

    assert outcome == {"outcome": "changed", "detail": "Subject holds one line"}
    assert what_was_sent(service, pages) == "Not sent"


def test_an_edit_to_a_field_the_page_never_had_sends_nothing(
    service: TestClient, pages: str
) -> None:
    _, send = filled(service, pages)
    parked = park(service, send)

    outcome = send_parked(service, parked, {"Signature": "Rowan"})

    assert outcome == {
        "outcome": "changed",
        "detail": "The page has no field Signature to put your words in",
    }
    assert what_was_sent(service, pages) == "Not sent"


def test_a_page_that_changed_after_parking_is_not_sent(
    service_with_pages_behind_running: TestClient, pages: str, page_signal: str
) -> None:
    service = service_with_pages_behind_running
    _, send = filled(service, pages, f"?changes&change={page_signal}")
    parked = park(service, send)
    apply_page_change(pages, page_signal)

    outcome = send_parked(service, parked)

    assert outcome == {
        "outcome": "changed",
        "detail": "The page changed after Atlas filled it (Message no longer says what the card "
        "shows)",
    }


def test_a_click_whose_page_never_settles_is_unknown(tmp_path: Path, pages: str) -> None:
    # The page stops answering for 10 s once Send is pressed: longer than this send may take.
    with service_on(tmp_path, give_up_after=8) as service:
        _, send = filled(service, pages, "?hangs")
        parked = park(service, send)

        outcome = send_parked(service, parked)

        assert outcome == {
            "outcome": "unknown",
            "detail": "Atlas clicked Send, but the page never settled.",
        }
        tabs = service.post("/browser/tabs", json={"action": "list", **ASKER})
        assert tabs.status_code == 200, tabs.text
        assert any(
            tab["current"] and tab["url"] == f"{pages}/inmail.html?hangs"
            for tab in tabs.json()["tabs"]
        )
        assert send_parked(service, parked)["outcome"] == "expired"


def test_a_page_parked_longer_than_it_may_wait_has_expired(tmp_path: Path, pages: str) -> None:
    app = create_app(data_dir=tmp_path, key_hash=hash_of(KEY), headless=True, parked_for=1.0)
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as short:
        _, send = filled(short, pages)
        parked = park(short, send)
        time.sleep(1.5)

        outcome = send_parked(short, parked)

    assert outcome["outcome"] == "expired"


def test_closing_its_own_tab_never_puts_atlas_on_the_parked_page(
    tmp_path: Path, pages: str
) -> None:
    app = create_app(data_dir=tmp_path, key_hash=hash_of(KEY), headless=True)
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as alone:
        _, send = filled(alone, pages)
        parked = park(alone, send)  # the parked tab is now the only other one
        tabs = alone.post("/browser/tabs", json={"action": "list", **ASKER}).json()["tabs"]
        own = next(tab["tab"] for tab in tabs if tab["current"])

        alone.post("/browser/tabs", json={"action": "close", "tab": own, **ASKER})
        page = alone.post("/browser/snapshot", json=ASKER).json()
        outcome = send_parked(alone, parked)

    assert page["url"] == "about:blank"
    assert outcome["outcome"] == "sent"


def test_approving_while_the_rep_has_control_waits_until_they_hand_back(
    service: TestClient, pages: str
) -> None:
    _, send = filled(service, pages)
    parked = park(service, send)
    service.post("/browser/release", json=ASKER)
    service.post("/screen/take-over")
    try:
        waiting = service.post("/parked/send", json={"parked_id": parked["parked_id"], "edits": {}})
    finally:
        service.post("/screen/hand-back")

    # Asked to wait its turn (423), not refused: the card goes once they hand back.
    assert waiting.status_code == 423
    assert waiting.json()["waiting"] is True
    assert "hand" in waiting.json()["error"]
    assert send_parked(service, parked)["outcome"] == "sent"


def test_a_page_that_reloaded_has_expired(
    service_with_pages_behind_running: TestClient, pages: str, page_signal: str
) -> None:
    service = service_with_pages_behind_running
    _, send = filled(service, pages, f"?reloads&change={page_signal}")
    parked = park(service, send)
    apply_page_change(pages, page_signal)

    outcome = send_parked(service, parked)

    assert outcome["outcome"] == "expired"


def test_a_released_page_is_gone(service: TestClient, pages: str) -> None:
    _, send = filled(service, pages)
    parked = park(service, send)

    service.post("/parked/release", json={"parked_id": parked["parked_id"]})

    assert send_parked(service, parked)["outcome"] == "expired"


def test_a_plain_click_on_a_send_button_is_refused_and_sends_nothing(
    service: TestClient, pages: str
) -> None:
    _, send = filled(service, pages)

    response = service.post("/browser/click", json={"ref": send, **ASKER})

    assert response.status_code == 403
    assert "ProposeElementClick" in response.json()["error"]
    assert what_was_sent(service, pages) == "Not sent"


def typed_subject(service: TestClient, pages: str) -> None:
    """The reply form with its subject typed, the subject field focused."""
    page = service.post(
        "/browser/navigate", json={"url": f"{pages}/send-form.html", **ASKER}
    ).json()
    subject = ref(str(page["snapshot"]), "textbox", "Subject")
    service.post("/browser/type", json={"ref": subject, "text": "Q3 numbers", **ASKER})


def result(service: TestClient) -> str:
    snapshot = str(service.post("/browser/snapshot", json=ASKER).json()["snapshot"])
    found = re.search(r"(Sent: [^\n]*|Searched|Nothing yet)", snapshot)
    assert found, snapshot
    return found.group(1)


def test_enter_in_a_form_whose_button_sends_is_refused(service: TestClient, pages: str) -> None:
    typed_subject(service, pages)

    response = service.post("/browser/press", json={"key": "Enter", **ASKER})

    assert response.status_code == 403
    assert "Send" in response.json()["error"]
    assert result(service) == "Nothing yet"


def test_enter_in_a_message_box_whose_form_has_a_send_button_is_refused(
    service: TestClient, pages: str
) -> None:
    filled(service, pages, "?entersends")  # the message box, typed last, has focus

    response = service.post("/browser/press", json={"key": "Enter", **ASKER})

    assert response.status_code == 403
    early = service.post(
        "/browser/navigate", json={"url": f"{pages}/inmail.html?early", **ASKER}
    ).json()
    assert "Not early" in str(early["snapshot"])


def test_enter_in_a_search_box_still_searches(service: TestClient, pages: str) -> None:
    page = service.post(
        "/browser/navigate", json={"url": f"{pages}/send-form.html", **ASKER}
    ).json()
    query = ref(str(page["snapshot"]), "textbox", "Find")
    service.post("/browser/type", json={"ref": query, "text": "Priya", **ASKER})

    response = service.post("/browser/press", json={"key": "Enter", **ASKER})

    assert response.status_code == 200
    assert result(service) == "Searched"


def chat_typed(service: TestClient, pages: str, box: str = "Message Priya") -> str:
    """The chat page with words typed in the box labelled `box`, which has focus; what the
    chat sent, read in another tab of the site, is `chat_sent`."""
    page = service.post("/browser/navigate", json={"url": f"{pages}/composer.html", **ASKER})
    assert page.status_code == 200, page.text
    field = ref(str(page.json()["snapshot"]), "textbox", box)
    typed = service.post("/browser/type", json={"ref": field, "text": "Hi Priya", **ASKER})
    assert typed.status_code == 200, typed.text
    return str(field)


def chat_sent(service: TestClient, pages: str) -> str:
    page = service.post(
        "/browser/navigate", json={"url": f"{pages}/composer.html?show", **ASKER}
    ).json()
    found = re.search(r"(Sent: [^\n]*|Not sent)", str(page["snapshot"]))
    assert found, page["snapshot"]
    return found.group(1)


def test_enter_in_a_chat_box_outside_any_form_is_refused(service: TestClient, pages: str) -> None:
    # Slack, WhatsApp and LinkedIn messages have no form: Enter there sends by the page's script.
    chat_typed(service, pages)

    response = service.post("/browser/press", json={"key": "Enter", **ASKER})

    assert response.status_code == 403
    assert "Send now" in response.json()["error"]
    assert chat_sent(service, pages) == "Not sent"


def test_typing_a_line_break_in_a_chat_box_is_refused(service: TestClient, pages: str) -> None:
    box = chat_typed(service, pages)

    typed = service.post("/browser/type", json={"ref": box, "text": "Hi Priya\n", **ASKER})

    assert typed.status_code == 403
    assert chat_sent(service, pages) == "Not sent"


def test_enter_in_a_document_editor_still_starts_a_new_line(
    service: TestClient, pages: str
) -> None:
    chat_typed(service, pages, box="Meeting notes")

    response = service.post("/browser/press", json={"key": "Enter", **ASKER})

    assert response.status_code == 200, response.text


def test_the_button_enter_in_a_chat_box_presses_is_parked_and_sent_on_approve(
    service: TestClient, pages: str
) -> None:
    chat_typed(service, pages)

    response = service.post("/browser/park", json=ASKER)
    assert response.status_code == 200, response.json()
    outcome = send_parked(service, response.json())

    assert response.json()["button"] == "Send now"
    assert outcome["outcome"] == "sent"
    assert chat_sent(service, pages) == "Sent: Hi Priya"


def framed_chat(service: TestClient, pages: str, frame: str) -> None:
    """The chat box in a frame (`frame`: "same" site or "other"), focused, with words in it."""
    page = service.post(
        "/browser/navigate", json={"url": f"{pages}/framed-composer.html?{frame}", **ASKER}
    )
    assert page.status_code == 200, page.text


def test_enter_in_a_chat_box_in_a_frame_from_the_same_site_is_refused(
    service: TestClient, pages: str
) -> None:
    framed_chat(service, pages, "same")

    evidence = service.post("/browser/evidence", json={"key": "Enter", **ASKER})
    response = service.post("/browser/press", json={"key": "Enter", **ASKER})

    assert evidence.json()["context"]["sends"] is True
    assert response.status_code == 403
    assert "Send now" in response.json()["error"]


def test_the_button_enter_in_a_framed_chat_box_presses_is_parked_and_sent_on_approve(
    service: TestClient, pages: str
) -> None:
    framed_chat(service, pages, "same")

    response = service.post("/browser/park", json=ASKER)
    assert response.status_code == 200, response.json()
    outcome = send_parked(service, response.json())

    assert response.json()["button"] == "Send now"
    assert outcome["outcome"] == "sent"
    assert chat_sent(service, pages) == "Sent: Hi Priya"


def test_enter_where_focus_is_in_a_frame_from_another_site_is_refused_unseen(
    service: TestClient, pages: str
) -> None:
    framed_chat(service, pages, "other")

    evidence = service.post("/browser/evidence", json={"key": "Enter", **ASKER})
    tab = service.post("/browser/evidence", json={"key": "Tab", **ASKER})
    response = service.post("/browser/press", json={"key": "Enter", **ASKER})

    assert evidence.status_code == 403
    assert "another site" in evidence.json()["error"]
    assert tab.json()["context"]["sends"] is False
    # Keys into a frame from another site already wait for Take over (`credentials.FOCUSED`).
    assert response.status_code == 409, response.text


def subject_field(service: TestClient, pages: str) -> int:
    page = service.post("/browser/navigate", json={"url": f"{pages}/send-form.html", **ASKER})
    assert page.status_code == 200, page.text
    return ref(str(page.json()["snapshot"]), "textbox", "Subject")


def test_typing_a_line_break_that_would_press_a_send_is_refused(
    service: TestClient, pages: str
) -> None:
    # browser-use types a line break as Enter.
    subject = subject_field(service, pages)

    typed = service.post("/browser/type", json={"ref": subject, "text": "Q3 numbers\n", **ASKER})

    assert typed.status_code == 403
    assert "Send" in typed.json()["error"]
    assert result(service) == "Nothing yet"


def test_evidence_says_whether_typing_the_text_would_send(service: TestClient, pages: str) -> None:
    subject = subject_field(service, pages)

    def sends(text: str) -> object:
        evidence = service.post(
            "/browser/evidence", json={"ref": subject, "text": text, **ASKER}
        ).json()
        return evidence["context"]["sends"]

    assert sends("Q3 numbers\n") is True
    assert sends("Q3 numbers") is False


def test_text_typed_with_a_line_break_is_put_in_and_parked_by_the_button_enter_presses(
    service: TestClient, pages: str
) -> None:
    subject = subject_field(service, pages)

    response = service.post(
        "/browser/park", json={"field": subject, "text": "Q3 numbers\n", **ASKER}
    )
    assert response.status_code == 200, response.json()
    outcome = send_parked(service, response.json())

    assert response.json()["button"] == "Send"
    assert response.json()["fields"] == [
        {"label": "Subject", "value": "Q3 numbers", "one_line": True}
    ]
    assert outcome["outcome"] == "sent"
    assert result(service) == "Sent: Q3 numbers"


def test_evidence_says_whether_a_key_would_send(service: TestClient, pages: str) -> None:
    typed_subject(service, pages)

    def sends(key: str) -> object:
        evidence = service.post("/browser/evidence", json={"key": key, **ASKER}).json()
        return evidence["context"]["sends"]

    assert sends("Enter") is True
    assert sends("Tab") is False
    # Every way of writing Enter that browser-use presses as Enter, with or without modifiers.
    for enter in ("enter", "Return", "\n", "Q3\r", "NumpadEnter", "Control+Enter", "Meta+Return"):
        assert sends(enter) is True, repr(enter)
    assert sends("Shift+Tab") is False


def test_return_pressed_in_a_form_whose_button_sends_is_refused(
    service: TestClient, pages: str
) -> None:
    typed_subject(service, pages)

    response = service.post("/browser/press", json={"key": "Meta+Return", **ASKER})

    assert response.status_code == 403
    assert result(service) == "Nothing yet"


def test_the_button_enter_would_press_is_parked_and_sent_on_approve(
    service: TestClient, pages: str
) -> None:
    typed_subject(service, pages)

    response = service.post("/browser/park", json=ASKER)
    assert response.status_code == 200, response.json()
    parked = response.json()
    outcome = send_parked(service, parked)

    assert parked["button"] == "Send"
    assert parked["fields"] == [{"label": "Subject", "value": "Q3 numbers", "one_line": True}]
    assert outcome["outcome"] == "sent"
    assert result(service) == "Sent: Q3 numbers"


def test_an_ordinary_button_is_still_clicked(service: TestClient, pages: str) -> None:
    page = service.post("/browser/navigate", json={"url": f"{pages}/buttons.html", **ASKER}).json()

    clicked = service.post(
        "/browser/click",
        json={"ref": ref(str(page["snapshot"]), "button", "Open the report"), **ASKER},
    )

    assert clicked.status_code == 200
    assert "Report open" in clicked.json()["snapshot"]


@pytest.mark.parametrize(
    "target",
    [
        {"x": 80},
        {"y": 70},
        {"field": 1},
        {"text": "Changed without a field"},
        {"ref": 1, "x": 80, "y": 70},
        {"ref": 1, "field": 1, "text": "Changed before approval"},
        {"x": 80, "y": 70, "field": 1, "text": "Changed before approval"},
    ],
)
def test_incomplete_or_mixed_proposal_targets_refuse_without_changing_the_form(
    service: TestClient, pages: str, target: Json
) -> None:
    page, send = filled(service, pages)
    body = ref(str(page["snapshot"]), "textbox", "Message")
    target = {**target, **({"ref": send} if "ref" in target else {})}
    if "field" in target:
        target["field"] = body

    response = service.post("/browser/park", json={**ASKER, **target})

    assert response.status_code == 422, response.text
    retained = park(service, send)
    assert retained["fields"] == [
        {"label": "Subject", "value": "Q3 numbers", "one_line": True},
        {"label": "Message", "value": "Hi Priya, the numbers are in.", "one_line": False},
    ]


TASK = {**ASKER, "task_id": "inmail-task", "epoch": 1}


def parked_by_a_task(service: TestClient, pages: str) -> Json:
    """A task types the InMail in its own browser and parks it, then lets go while it waits for
    the rep's yes."""
    assert service.post("/tasks/claim", json=TASK).status_code == 200
    page = service.post("/browser/navigate", json={"url": f"{pages}/inmail.html", **TASK}).json()
    snapshot = str(page["snapshot"])
    body = ref(snapshot, "textbox", "Message")
    send = ref(snapshot, "button", "Send")
    service.post("/browser/type", json={"ref": body, "text": "Hi Priya, a call?", **TASK})
    response = service.post("/browser/park", json={"ref": send, **TASK})
    assert response.status_code == 200, response.json()
    service.post("/browser/release", json=TASK)
    return response.json()


def test_the_reps_yes_sends_the_page_in_the_browser_of_the_task_that_parked_it(
    service: TestClient, pages: str
) -> None:
    parked = parked_by_a_task(service, pages)

    response = service.post(
        "/parked/send", json={"parked_id": parked["parked_id"], "task_id": TASK["task_id"]}
    )

    assert response.status_code == 200, response.json()
    assert response.json()["outcome"] == "sent"


def test_a_stopped_tasks_parked_page_is_never_sent(service: TestClient, pages: str) -> None:
    parked = parked_by_a_task(service, pages)
    assert service.post("/tasks/stop", json=TASK).status_code == 200

    response = service.post(
        "/parked/send", json={"parked_id": parked["parked_id"], "task_id": TASK["task_id"]}
    )

    assert response.status_code == 409
    assert "stopped" in response.json()["error"]


def test_a_page_the_rep_sends_themselves_comes_to_the_front_and_is_no_longer_held(
    service: TestClient, pages: str
) -> None:
    parked = parked_by_a_task(service, pages)
    held = {"parked_id": parked["parked_id"], "task_id": TASK["task_id"]}

    assert service.post("/parked/show", json=held).status_code == 200

    # The rep sends it on the page; the card's Send can't send it a second time.
    assert service.post("/parked/send", json=held).json()["outcome"] == "expired"
    assert service.post("/parked/show", json=held).status_code == 410
    # The task resumes once the rep hands back, and finds the page in front.
    resumed = {**TASK, "epoch": 2}
    assert service.post("/tasks/claim", json=resumed).status_code == 200
    tabs = service.post("/browser/tabs", json={"action": "list", **resumed}).json()["tabs"]
    (front,) = [tab for tab in tabs if tab["current"]]
    assert front["title"] == "Message Priya Rao"
