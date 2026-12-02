"""Website challenges retain verified evidence; Atlas tries a captcha itself before Take over,
and hands over only a challenge that blocks necessary work: the computerUse Subagent that met it
reports it blocked, and the run that started it hands the user the screen."""

import pytest

from atlas.integrations.cloud_computer import Challenge
from atlas.tools.registry import assemble_tools
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool, subagent_steps
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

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
    """The chat holds Take over, as Grok Bot's main agent holds `request_box_help`
    (docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md): its own look at a page names it
    as the chat's step, not a report to make."""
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
