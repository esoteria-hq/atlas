"""A Preference saved before general asks were refused (`memory.how_much`) moves to the level as
the engine starts: a general "bring me less" sets Balanced to Quiet and leaves the user's own
Quiet or Eager as it is, leaves Preferences, and What Atlas did says so once as something Atlas
learned, never an action, however often the engine starts. A Preference naming a kind stays, and
so does a general ask for more (live round 2, 2026-11-19: a general "bring less" Preference made
the Decision model put a buyer's mail to sleep): Atlas offers it once as Eager, and nothing
changes until the user's yes."""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime

from atlas import bringing, paths
from atlas.api.app import create_app
from atlas.memory.store import MemoryStore
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc
from tests.api.slack_cards import decide, updates_until_settled
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

# Live DeepSeek saved these for "bring me less stuff" before such a save was refused.
GENERAL = (
    "Wants less brought to them: raise only what clearly needs their attention and leave the "
    "rest out, rather than sweeping up everything it notices."
)
PODCASTS = "Doesn't want to hear about podcast invitations."
# A general ask for more, which Quiet would turn upside down.
MORE = "Wants Atlas to be more proactive and flag more on its own."
WHERE = "Settings › What Atlas brings you"


@contextmanager
def engine(fake: FakeOpenAI) -> Generator[Rpc]:
    clock = MovableClock(datetime(2026, 11, 22, 9, tzinfo=UTC))
    app = create_app(openai=fake.client(), clock=clock, run_briefs=False, restart_within=0)
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        yield Rpc(socket)


def _saved(*preferences: str) -> None:
    for preference in preferences:
        assert MemoryStore().add("memory", preference, "preferences")["success"]


def _moved(rpc: Rpc) -> list[Json]:
    """What Atlas did's lines saying a Preference moved to the level, each with its words in full
    (`said`): learned, opening Settings' What Atlas brings you, and never an action."""
    page = rpc.call("trail.list")
    assert page["today"]["did"] == 0, "moving a Preference to the level is no action"
    assert rpc.call("trail.list", {"kind": "did"})["records"] == []
    return [
        {**record, "said": f"{record['text']} {record['detail']}"}
        for record in page["records"]
        if WHERE in (record.get("detail") or "")
        and record["kind"] == "learned"
        and record["link"] == {"to": "settings", "id": None, "tab": "bringing"}
    ]


def test_a_general_preference_at_balanced_moves_to_quiet_once_and_a_kind_stays(
    fake_openai: FakeOpenAI,
) -> None:
    _saved(GENERAL, PODCASTS)

    with engine(fake_openai):
        pass
    with engine(fake_openai) as rpc:
        page = rpc.call("bringing.read")
        moved = _moved(rpc)

    assert page["level"] == "quiet"
    assert page["preferences"] == [PODCASTS]
    [line] = moved
    assert GENERAL in line["said"] and "Quiet" in line["said"]


def test_a_level_the_user_chose_stays_and_the_general_preference_still_leaves(
    fake_openai: FakeOpenAI,
) -> None:
    bringing.save_level("eager")
    _saved(GENERAL)

    with engine(fake_openai) as rpc:
        page = rpc.call("bringing.read")
        [line] = _moved(rpc)

    assert (page["level"], page["preferences"]) == ("eager", [])
    assert GENERAL in line["said"] and "Eager" in line["said"]


def test_preferences_naming_a_kind_or_asking_for_more_change_nothing(
    fake_openai: FakeOpenAI,
) -> None:
    _saved(PODCASTS, MORE)

    with engine(fake_openai) as rpc:
        page = rpc.call("bringing.read")
        moved = _moved(rpc)

    assert (page["level"], page["preferences"], moved) == ("balanced", [PODCASTS, MORE], [])


def _offers(rpc: Rpc) -> list[Json]:
    return [card for card in rpc.call("approval.list")["cards"] if card["kind"] == "lessons.offer"]


def test_a_general_ask_for_more_is_offered_once_as_eager_and_only_the_yes_changes_it(
    fake_openai: FakeOpenAI,
) -> None:
    _saved(MORE, PODCASTS)

    with engine(fake_openai) as rpc:
        [offer] = _offers(rpc)
    with engine(fake_openai) as rpc:
        assert [card["id"] for card in _offers(rpc)] == [offer["id"]], "offered once, not again"
        page = rpc.call("bringing.read")
        assert (page["level"], page["preferences"]) == ("balanced", [MORE, PODCASTS])
        assert offer["heading"] == f'You asked me: "{MORE}" Bring you more, on Eager?'
        assert (offer["yes_word"], offer["no_word"]) == ("Set to Eager", "Not now")
        assert offer["offer"] == {
            "offer": "set_eager",
            "said": offer["heading"],
            "changes": "level",
            "change": "Eager",
        }

        decide(rpc, offer, "approve")

        assert updates_until_settled(rpc)[-1]["status"] == "sent"
        page = rpc.call("bringing.read")
        assert (page["level"], page["preferences"]) == ("eager", [PODCASTS])
        assert 'bringing: "eager"' in paths.config_file().read_text()
        [went] = [
            record
            for record in rpc.call("trail.list")["records"]
            if record["id"] == f"card:{offer['id']}"
        ]
        assert went["text"] == "Set what Atlas brings you to Eager"
    with engine(fake_openai) as rpc:
        assert _offers(rpc) == []


def test_not_now_on_the_eager_offer_keeps_everything_and_it_never_comes_again(
    fake_openai: FakeOpenAI,
) -> None:
    _saved(MORE)
    with engine(fake_openai) as rpc:
        [offer] = _offers(rpc)
        decide(rpc, offer, "dismiss")

    with engine(fake_openai) as rpc:
        page = rpc.call("bringing.read")
        offers = _offers(rpc)

    assert offers == []
    assert (page["level"], page["preferences"]) == ("balanced", [MORE])


def test_a_level_the_user_chose_is_never_offered_over(fake_openai: FakeOpenAI) -> None:
    bringing.save_level("balanced")
    _saved(MORE)

    with engine(fake_openai) as rpc:
        offers = _offers(rpc)

    assert offers == []
