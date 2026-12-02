"""A stuck card's need line (`atlas.store.stuck_needs`): Atlas's own when it is one plain sentence
that says it, and for every fix the engine's own plain line otherwise, naming the app for a
Connect; a reason longer than a line, in more than one sentence, or asking for a connection
without naming the app, is refused."""

import pytest

from atlas.store.connections import Connection
from atlas.store.lifecycles import ConnectionState
from atlas.store.stuck_cards import FIXES
from atlas.store.stuck_needs import MOST_CHARS, need, refusal

# A card's reason as the engine or an older Atlas wrote it: what happened, never what to do.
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


def test_a_story_in_stuck_reason_is_refused_for_one_sentence() -> None:
    refused = refusal(STORY, "take_over", None)

    assert refused is not None
    assert "one plain sentence" in refused
    assert "text" in refused


def test_a_connect_that_doesnt_name_its_app_is_refused() -> None:
    refused = refusal("Atlas needs access to read the failure.", "connect", "github")

    assert refused is not None
    assert "GitHub" in refused
    assert need("connect", "github", "Atlas needs access to read the failure.") == (
        "Connect GitHub so Atlas can carry on with this work."
    )


@pytest.mark.parametrize(
    ("holds", "expected"),
    [
        ((), "Reconnect Slack so Atlas can read and act there again."),
        (("Post in #deals",), "Reconnect Slack so Atlas can post in #deals."),
        ((None,), "Reconnect Slack so Atlas can carry on with the work it holds."),
        (("Post in #deals", None), "Reconnect Slack so Atlas can carry on with 2 things it holds."),
        (
            ("Post " + "long " * 40,),
            "Reconnect Slack so Atlas can carry on with the work it holds.",
        ),
    ],
)
def test_reconnect_uses_engine_words_for_what_is_held(
    holds: tuple[str | None, ...], expected: str
) -> None:
    assert (
        need(
            "connect",
            "slack",
            "Connect Slack so Atlas can read it.",
            lost_app="Slack",
            holds=holds,
        )
        == expected
    )


def test_first_connection_keeps_connect_words() -> None:
    assert need("connect", "github", STORY, lost_app=None) == (
        "Connect GitHub so Atlas can carry on with this work."
    )


def _custom(name: str, state: ConnectionState = "needs_reconnect") -> Connection:
    """A custom connection the user named `name` on Connectors."""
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


def test_a_connects_refusal_names_a_lost_custom_connection_never_a_connected_one() -> None:
    accounts = [_custom("Acme ERP", state="connected"), _custom("Company CRM")]

    refused = refusal("Atlas needs access to read the accounts.", "connect", "custom_mcp", accounts)

    assert refused is not None
    assert "name Company CRM in it" in refused
    assert "Acme ERP" not in refused
    assert refusal("Reconnect Acme ERP to read them.", "connect", "custom_mcp", accounts)


@pytest.mark.parametrize(
    ("lost", "named"),
    [
        (["Company CRM"], "Company CRM"),
        (["Company CRM", "Acme ERP"], "Company CRM and Acme ERP"),
        ([], "Custom MCP"),
    ],
)
def test_a_custom_connects_own_line_names_the_lost_custom_connections(
    lost: list[str], named: str
) -> None:
    accounts = [*(_custom(name) for name in lost), _custom("Notes", state="connected")]

    assert need("connect", "custom_mcp", STORY, accounts=accounts) == (
        f"Connect {named} so Atlas can carry on with this work."
    )
