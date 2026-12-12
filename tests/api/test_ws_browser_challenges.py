"""Website challenges retain verified evidence; Atlas tries a captcha itself before Take over,
and hands over only a challenge that blocks necessary work."""

import pytest

from atlas.integrations.cloud_computer import Challenge
from atlas.tools.registry import assemble_tools
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import browse, run_tool, subagent_steps, tool_output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

SITE = "https://portal.acme.com/"
REPORT_IT = (
    "report it blocked, for the run that started you to bring the user in (RequestTakeOver or "
    "a LeaveLoginCard),"
)
TRY_FIRST = (
    "Try it yourself first: tick its checkbox, press and hold its button (ClickElement or "
    "ClickPoint with mode hold and hold_ms), or work its puzzle or picture with "
    "LocatePageTarget and the pixel tools. Two tries at most: if it still stands, the cloud "
    "computer refuses a third, so reuse facts already verified, label optional gaps and finish "
    f"independent work; {REPORT_IT} only if it blocks required work."
)
REFUSED = (
    f"Reuse facts already verified, label optional gaps and finish independent work; {REPORT_IT} "
    "only if a human step blocks required work."
)


@pytest.mark.parametrize(
    ("challenge", "words", "guidance"),
    [
        (
            Challenge("cloudflare", "Just a moment..."),
            "Cloudflare is checking whether a person is browsing",
            TRY_FIRST,
        ),
        (Challenge("captcha", "reCAPTCHA"), "The page asks for a CAPTCHA (reCAPTCHA)", TRY_FIRST),
        (Challenge("refused", "HTTP 403"), "The site refused the page (HTTP 403)", REFUSED),
    ],
)
def test_a_challenge_is_reported_on_the_step(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    challenge: Challenge,
    words: str,
    guidance: str,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(SITE, title="Acme portal", snapshot="", challenge=challenge)

    called = run_tool(fake_openai, rpc, "OpenUrl", {"url": SITE})

    assert called.result["challenge"] == {
        "kind": challenge.kind,
        "detail": challenge.detail,
        "route": "cloud",
    }
    seen = "Seen while browsing from the cloud."
    assert called.result["message"] == f"Opened Acme portal ({SITE}). {words}. {seen} {guidance}"
    [step] = subagent_steps(rpc)
    assert step["summary"] == f"Opened Acme portal ({SITE}). {words}. {seen}"


def test_the_chat_looking_at_a_refused_page_hands_the_user_the_screen_itself(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """The chat holds Take over (docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md)."""
    name_cloud_computer()
    challenge = Challenge("refused", "HTTP 403")
    fake_cloud_computer.page(SITE, title="Acme portal", snapshot="", challenge=challenge)
    run_tool(fake_openai, rpc, "OpenUrl", {"url": SITE})

    called = run_tool(fake_openai, rpc, "ReadPageElements", {})

    message = str(called.result["message"])
    assert "use RequestTakeOver only if a human step blocks required work" in message, message
    assert "report it blocked" not in message


def test_take_over_is_for_a_captcha_atlas_tried_and_could_not_pass() -> None:
    name_cloud_computer()
    tools, catalog = assemble_tools("chat")
    [words] = [str(t["description"]) for t in [*tools, *catalog] if t["name"] == "RequestTakeOver"]
    assert "A CAPTCHA is tried first by whoever drives the page" in words
    assert "only after it was tried and could not be passed" in words
    assert "Never automate a CAPTCHA" not in words


def test_bot_wall_reports_loop_stopping_and_take_over_guidance(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    challenge = Challenge("bot_wall", "Akamai", route="cloud")
    fake_cloud_computer.page(SITE, title="Access Denied", snapshot="", challenge=challenge)

    opened = run_tool(fake_openai, rpc, "OpenUrl", {"url": SITE})
    snap = run_tool(fake_openai, rpc, "ReadPageElements", {})

    assert opened.result["challenge"] == {"kind": "bot_wall", "detail": "Akamai", "route": "cloud"}
    opened_msg = str(opened.result["message"])
    assert "The site blocked automated browsing (Akamai)." in opened_msg
    assert "Browsing through this Mac in Connectors" in opened_msg
    assert "Do not retry, reload in a loop, or try to bypass it" in opened_msg
    assert REPORT_IT in opened_msg
    [step] = subagent_steps(rpc)
    assert step["summary"] == (
        f"Opened Access Denied ({SITE}). The site blocked automated browsing (Akamai). "
        "Seen while browsing from the cloud."
    )

    snap_msg = str(snap.result["message"])
    assert 'use RequestTakeOver (reason "captcha" or "other")' in snap_msg
    assert "report it blocked" not in snap_msg


def test_read_page_text_surfaces_challenge_and_loop_stopping_guidance(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    challenge = Challenge("bot_wall", "Akamai", route="cloud")
    fake_cloud_computer.page(SITE, title="Access Denied", snapshot="", challenge=challenge)

    browse(
        fake_openai,
        rpc,
        "Read the page",
        ToolCall("OpenUrl", {"url": SITE}, call_id="open-1"),
        ToolCall("ReadPageText", {}, call_id="read-1"),
    )
    read_result = tool_output(fake_openai, "read-1")

    assert read_result["challenge"] == {
        "kind": "bot_wall",
        "detail": "Akamai",
        "route": "cloud",
    }
    read_msg = str(read_result["message"])
    assert read_msg.startswith("Read Acme (https://acme.test/) as text."), read_msg
    assert "The site blocked automated browsing (Akamai)." in read_msg
    assert "Browsing through this Mac in Connectors" in read_msg
    assert "Do not retry, reload in a loop, or try to bypass it" in read_msg
    assert REPORT_IT in read_msg


def test_login_wall_reports_sign_in_order_and_auth_take_over_guidance(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    challenge = Challenge("login_wall", "Sign in to Acme", route="cloud")
    fake_cloud_computer.page(SITE, title="Sign in to Acme", snapshot="", challenge=challenge)

    opened = run_tool(fake_openai, rpc, "OpenUrl", {"url": SITE})
    snap = run_tool(fake_openai, rpc, "ReadPageElements", {})

    assert opened.result["challenge"] == {
        "kind": "login_wall",
        "detail": "Sign in to Acme",
        "route": "cloud",
    }
    opened_msg = str(opened.result["message"])
    assert "The page requires signing in (Sign in to Acme)." in opened_msg
    assert "Do not loop retrying this URL" in opened_msg
    assert "sign-in skill order" in opened_msg
    assert REPORT_IT in opened_msg
    [step] = subagent_steps(rpc)
    assert step["summary"] == (
        f"Opened Sign in to Acme ({SITE}). The page requires signing in (Sign in to Acme). "
        "Seen while browsing from the cloud."
    )

    snap_msg = str(snap.result["message"])
    assert 'use RequestTakeOver (reason "auth")' in snap_msg
    assert "report it blocked" not in snap_msg
