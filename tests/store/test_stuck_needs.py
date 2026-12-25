"""A stuck card's need line (`atlas.store.stuck_needs`): Atlas's own when it is one plain
sentence, the engine's own plain line otherwise."""

import pytest

from atlas.store.connections import Connection
from atlas.store.lifecycles import ConnectionState
from atlas.store.stuck_cards import FIXES
from atlas.store.stuck_needs import MOST_CHARS, need, refusal

STORY = (
    "The failed job's annotation and traceback are only visible to an account with access to "
    "the repository. Main moved twice since the card you're seeing, and the red moved from one "
    "shard to another."
)


def _one_plain_sentence(line: str) -> bool:
    return len(line) <= MOST_CHARS and refusal(line, None, None) is None


@pytest.mark.parametrize("fix", FIXES)
def test_every_fix_gets_a_plain_need_line_when_atlas_words_tell_a_story(fix: str) -> None:
    connector = "github" if fix == "connect" else None

    line = need(fix, connector, STORY)

    assert _one_plain_sentence(line)
    assert line != STORY
    if fix == "connect":
        assert line.startswith("Connect GitHub")


@pytest.mark.parametrize(
    ("fix", "connector", "said"),
    [
        ("connect", "github", "Connect GitHub so Atlas can read why main is failing."),
        ("connect", "hubspot", "Connect HubSpot so Atlas can read Acme's open deals."),
        ("take_over", None, "Sign in to the Acme portal so Atlas can download March's invoices."),
        ("try_again", None, "Press Try again once Acme's portal is back up."),
    ],
)
def test_atlas_own_need_line_is_kept_when_it_says_it_in_one_sentence(
    fix: str, connector: str | None, said: str
) -> None:
    assert refusal(said, fix, connector) is None
    assert need(fix, connector, said) == said


def _custom(name: str, state: ConnectionState = "needs_reconnect") -> Connection:
    return Connection(
        id=f"conn-{name}",
        provider="custom_mcp",
        address="",
        name=name,
        scopes=(),
        state=state,
        problem=None,
        connected_at=1,
    )


def test_a_connect_for_a_custom_connection_may_name_it_as_the_user_does() -> None:
    accounts = [_custom("Acme ERP", state="connected"), _custom("Company CRM")]
    said = "Reconnect Company CRM so Atlas can read Acme's accounts."

    assert refusal(said, "connect", "custom_mcp", accounts) is None
    assert need("connect", "custom_mcp", said, accounts=accounts) == said
