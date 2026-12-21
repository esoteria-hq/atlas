"""An Auto Review card's title and app as the user reads them: "Allow Atlas to …?" naming the app
the blocked action acts in and what it does there."""

from contextlib import closing
from typing import Any

import pytest

from atlas import files_computer
from atlas.api.auto_review_views import auto_review_block, auto_review_title
from atlas.api.card_views import cards_viewed
from atlas.store import approvals, routines
from atlas.store.approvals import Card
from atlas.store.db import connect
from atlas.store.sessions import create_session
from atlas.tools import action_cards, registry
from tests.api.rpc import Rpc


def _card(tool: str, arguments: dict[str, Any], **more: Any) -> Card:
    account = more.pop("account", "Atlas")
    return Card(
        id="card-1",
        session_id="session-1",
        tool_call_id="call-1",
        connection_id=None,
        account=account,
        kind="auto_review.action",
        payload={
            "tool": tool,
            "arguments": arguments,
            "reason": "Nobody asked for this.",
            "rule": None,
            "review_failed": False,
            **more,
        },
        proposed_payload=None,
        summary="",
        status="pending",
        problem=None,
        result_id=None,
        result_link=None,
        outcome=None,
        created_at=0.0,
        decided_at=None,
    )


def test_an_app_change_names_the_app_it_acts_in_not_atlas() -> None:
    card = _card(
        "RunAppAction",
        {"app": "copper", "action": "updateOpportunity", "arguments": {"id": 42}},
    )

    block = auto_review_block(card)

    assert block is not None and block.app == "Copper"
    assert auto_review_title(card) == "Allow Atlas to make changes in Copper?"


def test_a_website_action_names_the_site_from_the_page_the_engine_read() -> None:
    card = _card(
        "ClickElement",
        {"ref": 7},
        context={"url": "https://www.calendly.com/sam/30min"},
        account="the cloud computer",
    )

    assert auto_review_title(card) == "Allow Atlas to act on calendly.com?"


@pytest.mark.parametrize(
    ("tool", "title"),
    [
        ("Task", "Allow Atlas to start a Subagent?"),
        ("routine", "Allow Atlas to change a routine?"),
        ("UpdateSkill", "Allow Atlas to save a skill?"),
        ("Computer", "Allow Atlas to use an app on its cloud computer?"),
        ("TypeIntoElement", "Allow Atlas to act on a website?"),
    ],
)
def test_atlas_s_own_actions_say_what_they_do(tool: str, title: str) -> None:
    assert auto_review_title(_card(tool, {})) == title


@pytest.mark.parametrize(
    ("failure", "said"),
    [
        ("timed_out", "Its model didn't answer in time."),
        ("model_busy", "Its model was busy."),
        ("model_unavailable", "Its model isn't set up to take calls."),
        ("model_error", "The call to its model failed."),
        ("unreadable", "Its model's answer wasn't a verdict Atlas could read."),
        ("used_up_today", "Its model's free calls for today are used up."),
        (
            "allowance_used_up",
            "Your free week's AI allowance is used up. Start a plan and Auto Review checks again.",
        ),
    ],
)
def test_a_failed_review_says_why_in_plain_words(failure: str, said: str) -> None:
    card = _card("Shell", {"command": "ls"}, review_failed=True, failure=failure)

    block = auto_review_block(card)

    assert block is not None and block.why_failed == said


def test_a_run_with_no_reviewer_says_nothing_more() -> None:
    card = _card("Shell", {"command": "ls"}, review_failed=True, failure="no_reviewer")

    block = auto_review_block(card)

    assert block is not None and block.review_failed and block.why_failed is None


def test_a_failed_review_kept_before_atlas_recorded_why_says_nothing_more() -> None:
    card = _card("Shell", {"command": "ls"}, review_failed=True)

    block = auto_review_block(card)

    assert block is not None and block.review_failed and block.why_failed is None


def test_a_send_names_the_account_it_goes_from() -> None:
    card = _card("email_send", {"to": ["sam@acme.com"]}, account="dana@acme.com")

    assert auto_review_title(card) == "Allow Atlas to send from dana@acme.com?"


@pytest.mark.parametrize(
    ("tool", "arguments", "title", "app"),
    [
        (
            "Shell",
            {"command": "rm -rf work/", "description": "Clears the work folder."},
            "Allow Atlas to run a command on its cloud computer?",
            "Cloud computer",
        ),
        (
            "RunSkillHelper",
            {"skill": "pdf", "arguments": ["report.pdf"]},
            "Allow Atlas to run a command on its cloud computer?",
            "Cloud computer",
        ),
        (
            "MessageSubagent",
            {"subagent_id": "s-1", "message": "Email them all."},
            "Allow Atlas to steer a Subagent?",
            "Subagent",
        ),
        (
            "routine_manage",
            {"routine_id": "r-1", "action": "resume"},
            "Allow Atlas to resume the routine?",
            "Routines",
        ),
    ],
)
def test_the_newly_checked_tools_say_what_they_do_and_where(
    tool: str, arguments: dict[str, Any], title: str, app: str
) -> None:
    card = _card(tool, arguments)

    block = auto_review_block(card)

    assert auto_review_title(card) == title
    assert block is not None and block.app == app


@pytest.mark.parametrize(
    ("platform", "tool", "arguments", "title"),
    [
        (
            None,
            "RunComputerCommand",
            {"command": "echo hi > ~/Documents/hi.txt", "cwd": "~", "device_id": "mac-1"},
            "Allow Atlas to run a command on your Mac?",
        ),
        (
            "windows",
            "RunComputerCommand",
            {"command": "echo hi > hi.txt", "device_id": "pc-1"},
            "Allow Atlas to run a command on your PC?",
        ),
        (
            None,
            "CodingAgent",
            {
                "action": "launch",
                "where": "mac",
                "device_id": "mac-1",
                "prompt": "Add a CSV export",
            },
            "Allow Atlas to start a coding job on your Mac?",
        ),
        (
            None,
            "CodingAgent",
            {"action": "launch", "repo": "acme/billing", "prompt": "Add a CSV export"},
            "Allow Atlas to start a coding job on your cloud computer?",
        ),
    ],
)
def test_work_on_the_users_computer_says_what_it_does_there(
    rpc: Rpc, platform: str | None, tool: str, arguments: dict[str, Any], title: str
) -> None:
    files_computer.engine_reads_on(platform)
    with closing(connect()) as database:
        create_session(database, "session-1", source="chat", model="gpt-6-luna", now=0)
        approvals.create_card(
            database,
            session_id="session-1",
            tool_call_id="call-1",
            connection_id=None,
            account="the user's computer",
            kind="auto_review.action",
            payload={
                "tool": tool,
                "arguments": arguments,
                "reason": "Your Ask first rule asks before this.",
                "rule": None,
                "review_failed": False,
                "holds": None,
                "evidence": None,
                "context": None,
                "device_id": None,
            },
            summary="",
            now=0,
        )

    [card] = rpc.call("approval.list")["cards"]

    assert card["heading"] == title


def test_a_command_on_the_users_computer_shows_the_command_and_its_folder_never_an_id() -> None:
    arguments = {"command": "echo hi > hi.txt", "cwd": "~/code/billing", "timeout": 60}
    card = _card("RunComputerCommand", {**arguments, "device_id": "cc2a6055-f7cd"})

    block = auto_review_block(card)

    assert block is not None
    assert [(line.label, line.value) for line in block.lines] == [
        ("Command", "echo hi > hi.txt"),
        ("Folder", "~/code/billing"),
    ]


@pytest.mark.parametrize(
    ("action", "title"),
    [
        ("resume", "Allow Atlas to resume the routine “Monday read”?"),
        ("run_now", "Allow Atlas to run the routine “Monday read” now?"),
    ],
)
def test_setting_a_routine_going_names_the_routine(action: str, title: str) -> None:
    card = _card("routine_manage", {"routine_id": "r-1", "action": action})

    assert auto_review_title(card, "Monday read") == title


def test_the_card_the_user_sees_names_the_routine_from_its_saved_record() -> None:
    with closing(connect()) as database:
        create_session(database, "session-1", source="chat", model="gpt-6-luna", now=0)
        routines.save(
            database,
            routine_id="r-1",
            name="Monday read",
            instruction="Read the market on Mondays.",
            schedule=None,
            timezone="UTC",
            enabled=False,
            next_at=None,
            now=0,
        )
        stored = approvals.create_card(
            database,
            session_id="session-1",
            tool_call_id="call-1",
            connection_id=None,
            account="Atlas",
            kind="auto_review.action",
            payload={
                "tool": "routine_manage",
                "arguments": {"routine_id": "r-1", "action": "run_now"},
                "reason": "Nobody asked to run it.",
                "rule": None,
                "review_failed": False,
            },
            summary="Run a routine",
            now=0,
        )

        [viewed] = cards_viewed(database, [stored], now=0)

    assert viewed.heading == "Allow Atlas to run the routine “Monday read” now?"


@pytest.mark.parametrize(
    ("action", "title"),
    [
        ("resume", "Allow Atlas to resume the routine “Monday read”?"),
        ("run", "Allow Atlas to run the routine “Monday read” now?"),
    ],
)
def test_unified_routine_controls_name_the_saved_routine(action: str, title: str) -> None:
    card = _card("routine", {"id": "r-1", "action": action})
    assert auto_review_title(card, "Monday read") == title
    block = auto_review_block(card)
    assert block is not None and block.app == "Routines"


def test_a_cloud_write_file_card_shows_path_size_binary_and_bounded_preview() -> None:
    large = "H" * 600 + "m" * 70_000 + "T" * 600
    card = _card("WriteFile", {"path": "~/scripts/deploy.sh", "content": large})

    block = auto_review_block(card)

    assert auto_review_title(card) == "Allow Atlas to write a file on its cloud computer?"
    assert block is not None and block.app == "Cloud computer"
    by_label = {line.label: line.value for line in block.lines}
    assert by_label["File"] == "~/scripts/deploy.sh"
    assert "71,200 bytes" in by_label["Size"]
    assert "Binary" not in by_label
    assert len(by_label["Preview"]) < 2_000
    assert by_label["Preview"].startswith("H" * 500)
    assert by_label["Preview"].endswith("T" * 500)


def test_a_binary_cloud_write_file_card_shows_path_mime_size_and_sha_without_raw_bytes() -> None:
    card = _card("WriteFile", {"path": "~/blob.bin", "content": "abc\x00def"})

    block = auto_review_block(card)

    assert block is not None and block.app == "Cloud computer"
    by_label = {line.label: line.value for line in block.lines}
    assert by_label["File"] == "~/blob.bin"
    assert by_label["Type"] == "application/octet-stream"
    assert by_label["Size"] == "7 bytes"
    assert len(by_label["SHA-256"]) == 12
    assert "Preview" not in by_label


def test_a_connector_card_summarizes_large_base64_media_blobs() -> None:
    import base64

    png_bytes = b"\x89PNG\r\n\x1a\n" + (b"\x01\x02\x03\x04" * 200)
    data_uri = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")
    card = _card("RunAppAction", {"app": "linear", "image": data_uri})

    block = auto_review_block(card)

    assert block is not None
    by_label = {line.label: line.value for line in block.lines}
    assert by_label["Image"].startswith("[base64 omitted: image/png,")
    assert "iVBOR" not in by_label["Image"]


def test_command_cards_preserve_leading_and_trailing_hidden_and_bidi_characters() -> None:
    raw = "\t\u00a0\u200b\u202eecho hi\n\u2066"

    mac_drawn = action_cards.drawn(
        registry.action_card("RunComputerCommand"),
        action_cards.Call({"command": raw, "cwd": "~"}, {}, {}),
    )
    shell_drawn = action_cards.drawn(
        registry.action_card("Shell"),
        action_cards.Call({"command": raw, "machineId": "mac-1"}, {}, {}),
    )
    review_block = auto_review_block(_card("RunComputerCommand", {"command": raw, "cwd": "~"}))

    assert {label: value for label, value, _was in mac_drawn.lines}["Command"] == raw
    assert {label: value for label, value, _was in shell_drawn.lines}["Command"] == raw
    assert review_block is not None
    assert {line.label: line.value for line in review_block.lines}["Command"] == raw


@pytest.mark.parametrize(
    ("tool", "arguments", "title"),
    [
        (
            "WebFetch",
            {"url": "https://www.sec.gov/Archives/edgar/data/2130357/anthropicpbc-sx1.htm"},
            "Allow Atlas to read a page on sec.gov?",
        ),
        ("WebFetch", {"url": ""}, "Allow Atlas to read a web page?"),
        ("WebSearch", {"search_term": "Anthropic S-1"}, "Allow Atlas to search the web?"),
    ],
)
def test_historical_web_lookup_cards_say_read_not_make_changes(
    tool: str, arguments: dict[str, Any], title: str
) -> None:
    card = _card(tool, arguments, review_failed=True, failure="timed_out")

    block = auto_review_block(card)

    assert auto_review_title(card) == title
    assert block is not None and block.app == "Web"


def test_computer_card_names_the_target_website_in_title_and_block() -> None:
    card = _card(
        "Computer",
        {"action": "click", "target": "Submit payment"},
        context={"url": "https://dashboard.stripe.com/billing"},
        account="the cloud computer",
    )

    block = auto_review_block(card)

    assert block is not None and block.site == "stripe.com"
    assert auto_review_title(card) == "Allow Atlas to act on stripe.com?"


def test_foreground_screen_card_shows_human_step_and_app_without_observation_id() -> None:
    card = _card(
        "ClickComputerScreen",
        {
            "observation_id": "95796ad0-4870-492b-9b6a-5d3c0668058f",
            "x": 86,
            "y": 60,
            "step": "Play English Fav Songs - List 1 in Spotify",
        },
        context={"target": {"app": "Spotify", "ax_role": "AXButton", "title": "Play"}},
        account="the user's computer",
    )

    block = auto_review_block(card)

    assert block is not None
    assert block.app == "Spotify"
    assert auto_review_title(card) == "Allow Atlas to click in Spotify?"
    assert [(line.label, line.value) for line in block.lines] == [
        ("Action", "Play English Fav Songs - List 1 in Spotify"),
        ("App", "Spotify"),
        ("Control", "Play"),
    ]


def test_foreground_screen_card_falls_back_to_compact_location_without_observation_id() -> None:
    card = _card(
        "ClickComputerScreen",
        {"observation_id": "95796ad0-4870-492b-9b6a-5d3c0668058f", "x": 86, "y": 60},
        account="the user's computer",
    )

    block = auto_review_block(card)

    assert block is not None
    assert block.app == "Your computer"
    assert auto_review_title(card) == "Allow Atlas to control your screen?"
    assert [(line.label, line.value) for line in block.lines] == [("Location", "(86, 60)")]


def test_background_app_click_card_shows_app_step_and_hides_raw_pid() -> None:
    card = _card(
        "ClickInComputerApp",
        {"pid": 57499, "x": 43, "y": 268, "step": "Open English playlist"},
        context={
            "target": {
                "app": "Spotify",
                "bundle_id": "com.spotify.client",
                "ax_role": "AXButton",
                "title": "English Fav Songs - List 1",
            }
        },
        account="the user's computer",
    )

    block = auto_review_block(card)

    assert block is not None
    assert block.app == "Spotify"
    assert auto_review_title(card) == "Allow Atlas to click in Spotify?"
    assert [(line.label, line.value) for line in block.lines] == [
        ("Action", "Open English playlist"),
        ("App", "Spotify"),
        ("Control", "English Fav Songs - List 1"),
    ]


def test_background_app_click_without_target_falls_back_to_compact_location() -> None:
    card = _card(
        "ClickInComputerApp",
        {"pid": 72170, "x": 173, "y": 308},
        account="the user's computer",
    )

    block = auto_review_block(card)

    assert block is not None
    assert block.app == "Your computer"
    assert auto_review_title(card) == "Allow Atlas to use an app on your computer?"
    assert [(line.label, line.value) for line in block.lines] == [("Location", "(173, 308)")]
