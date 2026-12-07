"""browser_run_code: one Playwright function does a page's work in one call and returns what it
found, through an allow-list; a press that would send is refused for its card, and sign-in fields
stay out of reach."""

import json
import re
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cloud_computer.browser_run_code import STDIO_BYTES, WORKER
from tests.conftest import ASKER, service_on
from tests.test_working_a_page import open_page, ref_of

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None or not (WORKER / "node_modules" / "playwright-core").is_dir(),
    reason="browser_run_code's worker isn't installed (npm ci in cloud_computer/run_code)",
)


# How much of each line a script logs the worker keeps.
LOGGED_LINE_CHARS = 4000


def run(service: TestClient, code: str) -> dict[str, Any]:
    response = service.post("/browser/run-code", json={"code": code, **ASKER})
    assert response.status_code == 200, response.text
    return response.json()


def test_a_script_does_a_pages_work_in_one_call_and_returns_what_it_found(
    service: TestClient, pages: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/form.html", **ASKER})

    ran = run(
        service,
        """async (page) => {
          await page.getByLabel('Name').fill('Priya Shah');
          await page.getByLabel('Plan').selectOption('Team');
          await page.getByRole('button', { name: 'Save lead' }).click();
          console.log('saved');
          return { saved: await page.locator('#saved').innerText(), url: page.url() };
        }""",
    )

    assert ran["error"] is None
    assert ran["result"] == {"saved": "Saved Priya Shah on Team", "url": f"{pages}/form.html"}
    assert ran["stdio"] == [{"stream": "stdout", "text": "saved"}]
    assert "Saved Priya Shah on Team" in ran["page"]["snapshot"]


def test_a_script_fills_and_types_one_key_at_a_time_at_a_persons_pace(
    service: TestClient, pages: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/a-person-at-the-keys.html", **ASKER})

    filled = run(
        service,
        """async (page) => {
          await page.locator('#note').fill('Hi, Dana!');
          return await page.locator('#keys').innerText();
        }""",
    )
    typed = run(
        service,
        """async (page) => {
          await page.locator('#message').pressSequentially('Hi');
          await page.keyboard.type('Yo');
          return await page.locator('#keys').innerText();
        }""",
    )

    assert filled["error"] is None, filled
    keys = re.fullmatch(r'Keys: 9, typed "Hi, Dana!", shortest hold (\d+) ms', filled["result"])
    assert keys, filled["result"]
    assert int(keys[1]) >= 50
    held = re.fullmatch(r'Keys: 13, typed "Hi, Dana!HiYo", shortest hold (\d+) ms', typed["result"])
    assert held, typed["result"]
    assert int(held[1]) >= 50


def test_a_scripts_clicks_come_after_the_pointer_glides_there(
    service: TestClient, pages: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/a-person-at-the-keys.html", **ASKER})

    by_locator = run(
        service,
        """async (page) => {
          await page.locator('#go').click();
          return await page.locator('#pointer').innerText();
        }""",
    )
    at_point = run(
        service,
        """async (page) => {
          const box = await page.locator('#go').boundingBox();
          await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
          return await page.locator('#pointer').innerText();
        }""",
    )

    for ran in (by_locator, at_point):
        moves = re.fullmatch(r"Clicked after (\d+) pointer moves, trusted true", str(ran["result"]))
        assert moves, ran
        assert int(moves[1]) >= 8


def test_a_scripts_click_at_a_point_a_menu_covered_on_the_way_is_refused(
    service: TestClient, pages: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/hover-menu.html", **ASKER})

    ran = run(
        service,
        """async (page) => {
          const box = await page.locator('#download').boundingBox();
          await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
        }""",
    )

    assert ran["error"] is not None and "Something else is at that point" in str(ran["error"])
    assert "Nothing pressed" in ran["page"]["snapshot"]


def test_a_scripts_typing_stops_when_the_focus_leaves_the_field(
    service: TestClient, pages: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/focus-moves.html", **ASKER})

    ran = run(
        service, "async (page) => { await page.locator('#note').pressSequentially('abc def ghi'); }"
    )

    assert ran["error"] is not None and "focus left the field" in str(ran["error"]), ran
    assert "Pressed: 0" in ran["page"]["snapshot"]


def test_a_tab_a_script_types_stays_in_its_field(service: TestClient, pages: str) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/a-person-at-the-keys.html", **ASKER})

    ran = run(
        service,
        """async (page) => {
          await page.locator('#note').pressSequentially('a\tb');
          return [await page.locator('#message').inputValue(),
                  await page.locator('#note').inputValue()];
        }""",
    )

    assert ran["result"] == ["", "a\tb"], ran


def test_take_over_stops_a_scripts_typing_and_says_how_far_it_got(
    service: TestClient, pages: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/a-person-at-the-keys.html", **ASKER})
    note = "Thanks for the time today, Dana. Here is what we agreed. " * 3
    code = f"async (page) => {{ await page.locator('#message').pressSequentially({note!r}); }}"
    with ThreadPoolExecutor() as pool:
        typing = pool.submit(service.post, "/browser/run-code", json={"code": code, **ASKER})
        time.sleep(2.5)
        started = time.monotonic()
        took = service.post("/screen/take-over", json={})
        waited = time.monotonic() - started
        typed = typing.result(timeout=40)

    assert took.status_code == 200, took.text
    assert typed.status_code == 409, typed.text
    assert waited < 3, f"Take over waited {waited:.1f} s for the script to end"
    told = re.search(r"(\d+) of (\d+) characters typed", typed.json()["error"])
    assert told, typed.text
    assert 0 < int(told[1]) < len(note) == int(told[2])
    assert f"Tell the user {told[1]} of {told[2]} characters went in" in typed.json()["error"]


@pytest.mark.parametrize(
    "key",
    [
        "page.keyboard.press('x')",
        "page.keyboard.insertText('x')",
        "page.locator('#message').press('x')",
    ],
)
def test_take_over_stops_a_scripts_key_presses_at_the_next_one(
    service: TestClient, pages: str, key: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/a-person-at-the-keys.html", **ASKER})
    code = (
        "async (page) => { await page.locator('#message').focus(); "
        f"for (let n = 0; n < 400; n++) {{ await {key}; await page.waitForTimeout(20); }} }}"
    )
    with ThreadPoolExecutor() as pool:
        pressing = pool.submit(service.post, "/browser/run-code", json={"code": code, **ASKER})
        time.sleep(2.5)
        took = service.post("/screen/take-over", json={})
        pressed = pressing.result(timeout=40)

    assert took.status_code == 200, took.text
    assert pressed.status_code == 409, pressed.text
    assert "while Atlas was pressing keys" in pressed.json()["error"], pressed.text


def test_a_press_that_would_send_is_refused_for_its_card(service: TestClient, pages: str) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/composer.html", **ASKER})

    clicked = run(
        service,
        """async (page) => {
          await page.getByRole('textbox', { name: 'Message Priya' }).fill('Hello');
          await page.getByRole('button', { name: 'Send now' }).click();
        }""",
    )
    entered = run(
        service,
        "async (page) => { "
        "await page.getByRole('textbox', { name: 'Message Priya' }).press('Enter'); }",
    )

    for refused in (clicked, entered):
        assert refused["error"]["code"] == "policy_denied", refused
        assert "ClickElement" in refused["error"]["message"]
    assert "Not sent" in entered["page"]["snapshot"]


def test_a_click_at_a_point_is_checked_inside_a_shadow_root(
    service: TestClient, pages: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/shadow-send.html", **ASKER})

    clicked = run(service, "async (page) => { await page.mouse.click(120, 40); }")

    assert clicked["error"]["code"] == "policy_denied", clicked
    assert "ClickElement" in clicked["error"]["message"]
    assert "Not sent" in clicked["page"]["snapshot"]


def test_a_locator_cannot_click_a_send_control_inside_its_container(
    service: TestClient, pages: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/shadow-send.html", **ASKER})

    clicked = run(service, "async (page) => page.locator('x-send').click()")

    assert clicked["error"]["code"] == "policy_denied", clicked
    assert "Not sent" in clicked["page"]["snapshot"]


def test_in_page_javascript_and_other_blocked_calls_answer_policy_denied(
    service: TestClient, pages: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/form.html", **ASKER})

    for code in (
        "async (page) => page.evaluate('document.cookie')",
        "async (page) => page.context()",
        "async (page) => page.locator('#name').evaluate((el) => el.value)",
        "async (page) => page.goto('file:///etc/passwd')",
    ):
        error = run(service, code)["error"]
        assert error is not None and error["code"] == "policy_denied", code


def test_the_script_holds_nothing_of_the_process_running_it(
    service: TestClient, pages: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/form.html", **ASKER})

    for code in (
        "async (page) => typeof process + typeof require + typeof Buffer",
        "async (page) => page.goto.constructor('return process')()",
        "async (page) => Object.getPrototypeOf(page.url).constructor('return 1')()",
    ):
        ran = run(service, code)
        assert ran["result"] in ("undefinedundefinedundefined", None), code
        if ran["result"] is None:
            assert ran["error"] is not None, code


def test_a_sign_in_field_stays_out_of_reach(service: TestClient, pages: str) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/empty-credential.html", **ASKER})

    ran = run(service, "async (page) => { await page.getByLabel('Password').fill('hunter2'); }")

    assert ran["error"]["code"] == "policy_denied"
    assert "sign-in" in ran["error"]["message"]


def test_a_password_atlas_filled_is_out_of_a_scripts_reach(service: TestClient, pages: str) -> None:
    # ariaSnapshot prints input values: a page with a filled protected field refuses a script.
    owner = {"session_id": "signer", "task_id": "sign-in-to-acme", "trigger": "chat"}
    service.post("/browser/navigate", json={**owner, "url": f"{pages}/private-login.html"})
    filled = service.post(
        "/browser/fill-private",
        json={
            **owner,
            "origin": pages,
            "fields": [
                {
                    "id": "password",
                    "kind": "password",
                    "target": {"label": "Password"},
                    "value": "correct-horse-battery-9",
                }
            ],
        },
    )
    assert filled.status_code == 200, filled.text

    ran = service.post(
        "/browser/run-code",
        json={
            **owner,
            "code": "async (page) => [...await page.locator('body').ariaSnapshot()]"
            ".reverse().join('')",
        },
    )

    assert "correct-horse-battery-9" not in ran.text
    assert "9-yrettab-esroh-tcerroc" not in ran.text
    assert ran.status_code != 200 or ran.json()["result"] is None, ran.text


def test_a_script_has_its_own_seconds_past_a_pages_usual_budget(data_dir: Path, pages: str) -> None:
    with service_on(data_dir, give_up_after=3) as service:
        service.post("/browser/navigate", json={"url": f"{pages}/form.html", **ASKER})

        ran = run(service, "async (page) => { await page.waitForTimeout(4000); return 'waited'; }")

    assert ran["error"] is None, ran
    assert ran["result"] == "waited"


def test_a_script_that_says_or_returns_too_much_gets_a_clean_answer(
    service: TestClient, pages: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/form.html", **ASKER})

    many_lines = run(
        service,
        "async (page) => { for (let i = 0; i < 300; i++) console.log('row ' + i); return 1; }",
    )
    long_lines = run(
        service,
        "async (page) => { for (let i = 0; i < 200; i++) "
        f"console.log('x'.repeat({LOGGED_LINE_CHARS})); return 1; }}",
    )
    wide_result = run(service, "async (page) => '漢'.repeat(200000)")

    assert many_lines["result"] == 1 and len(many_lines["stdio"]) == 200
    assert many_lines["stdio"][0]["text"] == "row 0"
    assert long_lines["result"] == 1
    assert len(long_lines["stdio"]) == STDIO_BYTES // LOGGED_LINE_CHARS
    assert wide_result["error"]["code"] == "limit_exceeded"


@pytest.mark.parametrize("left_out", ["pace", "stdio_bytes"])
def test_a_call_without_its_pace_or_output_cap_stops_the_worker_before_it_connects(
    left_out: str,
) -> None:
    call = {
        "pace": {"hold": [50, 90], "gap": [80, 160], "budget": 2000, "check_every": 5},
        "stdio_bytes": STDIO_BYTES,
    }
    del call[left_out]

    worker = subprocess.run(
        ["node", str(WORKER / "worker.mjs")],
        input=json.dumps(call) + "\n",
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert worker.returncode != 0
    assert worker.stdout == ""
    assert f"browser_run_code's call has no {left_out}: the service must send it." in worker.stderr


def test_a_result_within_the_limit_comes_back_whole(service: TestClient, pages: str) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/form.html", **ASKER})

    ran = run(service, "async (page) => 'a'.repeat(250000)")

    assert ran["error"] is None, ran["error"]
    assert ran["result"] == "a" * 250000


def test_a_script_that_logs_control_characters_gets_its_result_back(
    service: TestClient, pages: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/form.html", **ASKER})

    ran = run(
        service,
        "async (page) => { for (let i = 0; i < 20; i++) "
        f"console.log(String.fromCharCode(1).repeat({LOGGED_LINE_CHARS})); "
        "return 'a'.repeat(150000); }",
    )

    assert ran["error"] is None, ran["error"]
    assert ran["result"] == "a" * 150000
    assert ran["stdio"][0] == {"stream": "stdout", "text": "\x01" * LOGGED_LINE_CHARS}
    assert sum(len(json.dumps(each["text"])) for each in ran["stdio"]) <= 64 * 1024


def test_a_script_that_throws_or_returns_no_function_says_so(
    service: TestClient, pages: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/form.html", **ASKER})

    thrown = run(service, "async (page) => { throw new Error('No such row') }")["error"]
    not_a_function = run(service, "42")["error"]

    assert thrown == {"code": "job_failed", "message": "No such row"}
    assert not_a_function["code"] == "invalid_input"


def test_downloads_still_land_in_atlas_downloads_after_a_script(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/download-feedback.html")
    run(service, "async (page) => page.title()")

    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "link", "Export leads")}
    )

    assert clicked.status_code == 200, clicked.text
    [download] = clicked.json()["download_updates"]
    assert download["path"] == "downloads/leads.csv"
