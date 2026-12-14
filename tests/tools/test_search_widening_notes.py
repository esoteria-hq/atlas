"""Empty filtered searches in email, Slack, and connected files carry a concrete widening note
(Grok Bot's search-coverage pattern), while already-broad searches stay terse."""

from pathlib import Path

from atlas.integrations.mail_types import SearchFields
from atlas.tools import email as email_tool
from atlas.tools import files as files_tool
from atlas.tools import slack as slack_tool
from atlas.tools.registry import definitions


def test_email_empty_filtered_search_includes_widening_note() -> None:
    note = email_tool.search_found_message(0, filtered=True)

    assert note.startswith("Found no threads.")
    assert "SearchEmailThreads" in note
    assert "no filters" in note


def test_email_empty_unfiltered_search_stays_terse() -> None:
    assert email_tool.search_found_message(0, filtered=False) == "Found no threads."


def test_email_filter_detection_distinguishes_broad_from_narrow() -> None:
    assert not email_tool.is_filtered(SearchFields())
    assert email_tool.is_filtered(SearchFields(words="PTO Q2"))
    assert email_tool.is_filtered(SearchFields(sender="alice@example.com"))
    assert email_tool.is_filtered(SearchFields(unread=True))
    assert email_tool.is_filtered(SearchFields(native="subject:invoice"))


def test_email_search_schema_tells_model_how_to_list_recent_mail() -> None:
    schema = next(tool for tool in definitions("chat") if tool["name"] == "SearchEmailThreads")
    assert "Omit all filters" in str(schema["description"])


def test_slack_empty_search_points_to_channel_listing_and_reading() -> None:
    note = slack_tool.search_found_message(0, 0)

    assert note.startswith("Found 0 messages.")
    assert "FindSlackPeopleAndChannels" in note
    assert "ReadSlackConversation" in note


def test_slack_nonempty_search_stays_unchanged() -> None:
    assert slack_tool.search_found_message(1, 1) == "Found 1 message."
    assert slack_tool.search_found_message(3, 3) == "Found 3 messages."


def test_files_empty_filtered_search_includes_widening_note() -> None:
    note = files_tool.search_found_message(0, filtered=True)

    assert note.startswith("Found no files.")
    assert "SearchConnectedFiles" in note
    assert "ReadConnectedFile" in note


def test_files_empty_unfiltered_search_stays_terse() -> None:
    assert files_tool.search_found_message(0, filtered=False) == "Found no files."


def test_using_connected_apps_description_does_not_force_preloading_before_ordinary_work() -> None:
    text = Path("skills/using-connected-apps/SKILL.md").read_text(encoding="utf-8")
    assert "read this before your first step in the app" not in text
