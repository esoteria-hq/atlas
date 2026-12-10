"""A tool says the shared words of what it does for the user (`action_words`), as its declared
facts say it does: a send on a card of its own says its card is what sends (`REACHES_PEOPLE`), a
direct send beside its draft card how Auto Review holds it (`SENT_DIRECTLY`), and an action that
spends credits on the user's connected tools what it may spend (`USES_CREDITS`)."""

from atlas.tools.action_words import REACHES_PEOPLE, SENT_DIRECTLY, USES_CREDITS
from atlas.tools.registry import Declaration, registered_names, tools_where

# The sends on a card of their own that reach no one by a message, so don't say REACHES_PEOPLE.
REACH_NO_ONE = {
    "PublishGitHubBranch": "it pushes a branch to the user's repository; its card names no one",
}


def _says(tool: Declaration, words: str) -> bool:
    return words in (tool.governance.effects.requested_action or str(tool.schema["description"]))


def _row_does(tool: Declaration, effect: str) -> bool:
    return tool.connector.row is not None and tool.connector.row[1] == effect


def test_a_send_on_a_card_of_its_own_says_its_card_sends() -> None:
    sends_on_its_card = tools_where(
        lambda tool: (
            _row_does(tool, "sends")
            and tool.governance.effects.makes_card
            and tool.connector.drafts is None
        )
    )
    unsaid = sorted(
        sends_on_its_card
        - tools_where(lambda tool: _says(tool, REACHES_PEOPLE))
        - REACH_NO_ONE.keys()
    )
    assert unsaid == [], (
        f"{unsaid} send on a card of their own: add `action_words.REACHES_PEOPLE` to each one's "
        "description, or, for one that reaches no one, add it to REACH_NO_ONE here with why."
    )
    assert sorted(REACH_NO_ONE.keys() - registered_names()) == []


def test_a_direct_send_beside_its_draft_card_says_how_auto_review_holds_it() -> None:
    unsaid = sorted(
        tools_where(
            lambda tool: tool.connector.drafts is not None and not _says(tool, SENT_DIRECTLY)
        )
    )
    assert unsaid == [], (
        f"{unsaid} send directly beside a draft card: add `action_words.SENT_DIRECTLY` to each "
        "one's description."
    )


def test_an_action_that_spends_on_the_users_tools_says_what_it_may_spend() -> None:
    unsaid = sorted(
        tools_where(
            lambda tool: (
                _row_does(tool, "spends")
                and tool.governance.spends_credits
                and not _says(tool, USES_CREDITS)
            )
        )
    )
    assert unsaid == [], (
        f"{unsaid} spend credits on the user's connected tools (a row that spends, and "
        "spends_credits=True): add "
        "`action_words.USES_CREDITS` to each one's description."
    )
