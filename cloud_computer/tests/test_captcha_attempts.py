"""Atlas tries a captcha itself before the user is handed the Screen: a checkbox clicked, a
press-and-hold held long enough, and each challenge's outcome counted per site per day as
attempted, passed or handed over."""

from fastapi.testclient import TestClient

from tests.conftest import ASKER
from tests.test_working_a_page import Json, open_page, ref_of

CAPTCHA = {"kind": "captcha", "detail": "reCAPTCHA", "route": "cloud"}
HOLD = {"kind": "captcha", "detail": "HUMAN", "route": "cloud"}
OWNER = {"session_id": "pixels", "trigger": "chat", "task_id": "challenge-task", "epoch": 1}


def outcomes(service: TestClient, kind: str) -> dict[str, int]:
    counts = service.get("/challenges").json()
    [day] = counts["outcomes"]["cloud"].values()  # the service's day, even past midnight UTC
    return day["127.0.0.1"][kind]


def hold(service: TestClient, page: Json, hold_ms: int) -> Json:
    response = service.post(
        "/browser/click",
        json={
            **ASKER,
            "ref": ref_of(page, "button", "Press & Hold"),
            "mode": "hold",
            "hold_ms": hold_ms,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_a_checkbox_challenge_clears_when_atlas_clicks_it(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/checkbox-challenge.html")
    assert page["challenge"] == CAPTCHA

    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "checkbox", "I'm not a robot")}
    )

    assert clicked.status_code == 200, clicked.text
    assert clicked.json()["challenge"] is None
    assert "sales@acme.example" in clicked.json()["snapshot"]
    assert outcomes(service, "captcha") == {"attempted": 1, "passed": 1}


def test_a_press_and_hold_challenge_clears_only_after_holding_long_enough(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/press-and-hold.html")
    assert page["challenge"] == HOLD

    too_short = hold(service, page, 500)
    assert too_short["challenge"] == HOLD
    assert "Hold longer" in str(too_short["snapshot"])

    held = hold(service, too_short, 2500)

    assert held["challenge"] is None
    assert "Human confirmed" in str(held["snapshot"])
    assert outcomes(service, "captcha") == {"attempted": 1, "passed": 1}


def test_a_challenge_page_can_be_observed_and_held_by_its_pixels(
    service: TestClient, pages: str
) -> None:
    # A puzzle or picture challenge is worked from what the page shows, so its page is observed.
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    opened = service.post(
        "/browser/navigate", json={**OWNER, "url": f"{pages}/press-and-hold.html"}
    )
    assert opened.json()["challenge"] == HOLD
    observed = service.post("/browser/observe", json=OWNER)
    assert observed.status_code == 200, observed.text
    # The button is drawn at 40,40 and 160 wide by 60 high.
    target = {
        **OWNER,
        "observation_id": observed.json()["observation_id"],
        "x": 120,
        "y": 70,
        "mode": "hold",
        "hold_ms": 2500,
    }
    evidence = service.post("/browser/pixel-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    assert evidence.json()["context"]["pointer"]["hold_ms"] == 2500

    held = service.post(
        "/browser/click-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )

    assert held.status_code == 200, held.text
    assert held.json()["challenge"] is None
    assert "Human confirmed" in held.json()["snapshot"]
    assert outcomes(service, "captcha") == {"attempted": 1, "passed": 1}


def test_a_challenge_atlas_could_not_pass_is_counted_handed_over_at_take_over(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/press-and-hold.html")
    assert hold(service, page, 300)["challenge"] == HOLD

    taken = service.post("/screen/take-over", json={})

    assert taken.status_code == 200, taken.text
    assert outcomes(service, "captcha") == {"attempted": 1, "handed_over": 1}


def test_after_two_failed_tries_another_is_refused_and_the_user_is_handed_the_screen(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/press-and-hold.html")
    first = hold(service, page, 300)
    second = hold(service, first, 300)

    third = service.post(
        "/browser/click",
        json={
            **ASKER,
            "ref": ref_of(second, "button", "Press & Hold"),
            "mode": "hold",
            "hold_ms": 2500,
        },
    )
    read = service.post("/browser/snapshot", json=ASKER)

    assert (first["challenge"], second["challenge"]) == (HOLD, HOLD)
    assert third.status_code == 409, third.text
    assert third.json()["error"] == (
        "The CAPTCHA (HUMAN) still stands after 2 tries, so Atlas won't try it again: hand the "
        "user the Screen with browser_ask_user (purpose sign-in) and say what it is."
    )
    assert "Human confirmed" not in str(read.json()["snapshot"])
    assert outcomes(service, "captcha") == {"attempted": 1}


def test_a_hold_names_its_duration_and_only_a_hold_does(service: TestClient) -> None:
    for pointer in ({"mode": "hold"}, {"mode": "click", "hold_ms": 2000}):
        refused = service.post("/browser/click", json={**ASKER, "ref": 1, **pointer})
        assert refused.status_code == 422, refused.text
