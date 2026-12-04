"""Which tools' results hold words others wrote, as the evidence wrapper labels them and the send
rule reads them (`registry.from_others`): every read of the user's mail, chats, files, documents
and the web, any tool of an app or the web, and a tool no one registered; never Atlas's own
bookkeeping."""

import pytest

from atlas.tools import registry


@pytest.mark.parametrize(
    "name",
    [
        "ReadEmailThread",
        "SearchEmailThreads",
        "ReadSlackConversation",
        "SearchSlack",
        "ReadConnectedFile",
        "SearchConnectedFiles",
        "ReadNotionPage",
        "SearchNotion",
        "ReadLinearIssue",
        "ListCalendarEvents",
        "WebFetch",
        "WebSearch",
        "ReadPageText",
        "Read",
        "SearchFiles",
        "ReadMessageFile",
        "ReadRetainedSource",
        "Task",
        "CheckSubagent",
        "mcp__acme__read_ticket",
    ],
)
def test_reads_of_others_words_are_from_others(name: str) -> None:
    assert registry.from_others(name), name


@pytest.mark.parametrize(
    "name", ["SendToUser", "TodoWrite", "SetStatus", "UpdateMemory", "AskUserQuestion"]
)
def test_atlas_own_bookkeeping_is_not(name: str) -> None:
    assert not registry.from_others(name), name
