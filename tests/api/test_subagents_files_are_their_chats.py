"""A file a Subagent saved belongs to the chat that started it (ESO-437): the file list names that
chat as each file's root session, so Make shows a deck the chat and its Subagents each saved as one
piece, and its Change and Open the chat reach the chat, not the Subagent. A file made while the user
discussed a card stays the discussion's, the chat they typed in."""

from datetime import UTC, datetime, timedelta

from tests.api.document_records import atlas_s_own_work, discussion_of, helper_of, published, work
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

MADE = datetime(2026, 11, 25, 9, 55, tzinfo=UTC)


def root_sessions(rpc: Rpc) -> dict[str, str]:
    """Each listed file's chat, as Make reads it: its root session, else its own."""
    return {
        f["id"]: f.get("root_session_id", f["session_id"])
        for f in rpc.call("artifact.list")["files"]
    }


def test_every_save_of_a_deck_in_a_chat_names_that_chat_as_its_root(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    chat = work("chat", "Fabrikam kickoff", MADE)
    storyboard = published(helper_of(chat, MADE), "fabrikam-kickoff.pptx", MADE)
    later = MADE + timedelta(minutes=1)
    own = published(chat, "fabrikam-kickoff.pptx", later)
    built = published(helper_of(helper_of(chat, later), later), "fabrikam-kickoff.pptx", later)

    shown = root_sessions(rpc)

    assert {shown[storyboard], shown[own], shown[built]} == {chat.session_id}


def test_a_file_no_subagent_made_is_its_own_sessions(rpc: Rpc, clock: MovableClock) -> None:
    clock.now = MADE
    chat = work("chat", "Fabrikam kickoff", MADE)
    other = work("chat", "Northwind renewal", MADE)
    deck = published(chat, "fabrikam-kickoff.pptx", MADE)
    plan = published(other, "plan.docx", MADE)
    discussion = discussion_of(atlas_s_own_work("Fabrikam went quiet", MADE), MADE)
    asked = published(discussion, "one-pager.docx", MADE)
    by_its_subagent = published(helper_of(discussion, MADE), "one-pager.docx", MADE)

    shown = root_sessions(rpc)

    listed = {f["id"]: f for f in rpc.call("artifact.list")["files"]}
    assert "root_session_id" not in listed[deck], "a file that is its own session's names no root"
    assert shown[deck] == chat.session_id
    assert shown[plan] == other.session_id
    assert shown[asked] == shown[by_its_subagent] == discussion.session_id
