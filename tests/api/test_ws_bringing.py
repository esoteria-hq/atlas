"""Settings › What Atlas brings you over /ws (.scratch/proactivity-lessons/spec.md, The page): one
read for the whole page, and each change saved where the user's word in chat saves it: the level
and the hours and number in config.yaml, the standing checks in HEARTBEAT.md, a lesson's Remove,
Correct and Undo in LESSONS.md and its log, by the user on the page. Every change answers the page
as it now reads; one Atlas doesn't take is refused with why, in words."""

from datetime import UTC, date, datetime, timedelta

import pytest

from atlas import bringing, config, paths
from atlas.memory import lessons
from atlas.memory.lessons import Add, Evidence
from atlas.store import heartbeat_file
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.store.cards_log_records import AT, NOW, draft, ended, finding, seen, sent, wake_up

CI = "The user leaves CI failure mail from GitHub alone."
ACME = "The user answers Acme's procurement mail the same day."
SEEN = Evidence(date(2026, 11, 3), date(2026, 11, 16), 5, 0, 2, ("ec_1",))
PREFERENCE = "The user wants nothing about newsletters."
INVALID_PARAMS = -32602


def written() -> None:
    lessons.edit(
        [Add("Bring less", CI, SEEN, "left alone"), Add("Keep bringing", ACME, SEEN, "acted")],
        by="review",
        now=AT,
        forgotten=lambda _: False,
    )


@pytest.fixture(autouse=True)
def this_week(clock: MovableClock) -> None:
    clock.now = AT + timedelta(days=1)


def test_the_page_reads_every_part_in_one_call(rpc: Rpc) -> None:
    written()
    paths.memory_file().write_text(
        f"# MEMORY.md\n## Facts\n## How you sell\n## Preferences\n- {PREFERENCE}\n"
    )
    heartbeat_file.add("Watch for any charge over $100")
    bringing.save_level("quiet")

    page = rpc.call("bringing.read")

    assert page["level"] == "quiet"
    assert page["hours"] is None
    assert (page["notifications_a_day"], page["default_notifications_a_day"]) == (None, 3)
    assert page["standing_checks"] == [{"check": "Watch for any charge over $100", "area": None}]
    assert page["preferences"] == ["You want nothing about newsletters."]
    assert page["lessons"] == [
        {
            "section": "bring_less",
            "words": CI,
            "shown": "You leave CI failure mail from GitHub alone.",
            "record": "5 seen, 0 acted on, 2 dismissed, since Nov 3",
            "worded_by_user": False,
        },
        {
            "section": "keep_bringing",
            "words": ACME,
            "shown": "You answer Acme's procurement mail the same day.",
            "record": "5 seen, 0 acted on, 2 dismissed, since Nov 3",
            "worded_by_user": False,
        },
    ]
    assert [(each["op"], each["by"], each["undoable"]) for each in page["changes"]] == [
        ("add", "review", True),
        ("add", "review", True),
    ]


def test_this_weeks_number_counts_the_cards_atlas_brought_from_the_cards_log(rpc: Rpc) -> None:
    left = wake_up("pricing")
    finding(left)
    seen(left, "atlas", at=NOW + 60)
    renewal = wake_up("renewal")
    went = draft(renewal)
    # Ended, so the engine's recovery doesn't try to run the recorded work.
    ended(renewal)
    seen(went, "approval", at=NOW + 60)
    sent(went, at=NOW + 120)
    finding(wake_up("hiring"))

    assert rpc.call("bringing.read")["week"] == {
        "brought": 3,
        "seen": 2,
        "acted_on": 1,
        "dismissed": 0,
    }


def test_the_level_is_saved_and_changes_the_default_number(rpc: Rpc) -> None:
    page = rpc.call("bringing.set_level", {"level": "eager", "request_key": "k-level"})

    assert (page["level"], page["default_notifications_a_day"]) == ("eager", 20)
    assert bringing.level() == "eager"
    assert bringing.notifications_a_day() == 20


def test_the_hours_and_the_number_are_saved_as_the_chat_saves_them(rpc: Rpc) -> None:
    page = rpc.call(
        "bringing.set_writing_first",
        {
            "hours": {"start": "09:00", "end": "18:00"},
            "notifications_a_day": 4,
            "request_key": "k-hours",
        },
    )

    assert page["hours"] == {"start": "09:00", "end": "18:00"}
    assert page["notifications_a_day"] == 4
    assert config.writing_first().saved() == {
        "hours": {"start": "09:00", "end": "18:00"},
        "notifications_a_day": 4,
    }

    cleared = rpc.call("bringing.set_writing_first", {"hours": None, "notifications_a_day": None})
    assert (cleared["hours"], cleared["notifications_a_day"]) == (None, None)


def test_hours_that_start_and_end_together_are_refused_and_nothing_is_saved(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call(
            "bringing.set_writing_first",
            {"hours": {"start": "09:00", "end": "09:00"}, "notifications_a_day": 4},
        )

    assert refused.value.code == INVALID_PARAMS
    assert "start and an end that differ" in refused.value.message
    assert config.writing_first().notifications_a_day is None


def test_a_standing_check_is_added_and_removed(rpc: Rpc) -> None:
    added = rpc.call("bringing.add_check", {"check": "Tell me if Acme goes quiet"})
    assert added["standing_checks"] == [{"check": "Tell me if Acme goes quiet", "area": None}]
    assert "- Tell me if Acme goes quiet" in paths.heartbeat_file().read_text()

    removed = rpc.call("bringing.remove_check", {"check": "Tell me if Acme goes quiet"})
    assert removed["standing_checks"] == []


def test_an_areas_check_is_its_tune_text_listed_with_its_area(rpc: Rpc) -> None:
    rpc.call("bringing.add_check", {"check": "Tell me if Acme goes quiet"})
    added = rpc.call(
        "bringing.add_check", {"check": "Watch Fieldline's pricing page", "area": "marketing"}
    )

    assert added["standing_checks"] == [
        {"check": "Tell me if Acme goes quiet", "area": None},
        {"check": "Watch Fieldline's pricing page", "area": "marketing"},
    ]
    written = paths.heartbeat_file().read_text()
    assert "- Marketing (Tune): Watch Fieldline's pricing page" in written
    assert rpc.call("bringing.read")["standing_checks"] == added["standing_checks"]


def test_saving_an_areas_check_again_replaces_it_and_leaves_the_others(rpc: Rpc) -> None:
    rpc.call("bringing.add_check", {"check": "Tell me if Acme goes quiet"})
    rpc.call("bringing.add_check", {"check": "New invoices over $5k", "area": "finance"})
    rpc.call("bringing.add_check", {"check": "Watch Fieldline's pricing page", "area": "marketing"})

    replaced = rpc.call(
        "bringing.add_check", {"check": "Anything Fieldline launches", "area": "marketing"}
    )

    assert replaced["standing_checks"] == [
        {"check": "Tell me if Acme goes quiet", "area": None},
        {"check": "New invoices over $5k", "area": "finance"},
        {"check": "Anything Fieldline launches", "area": "marketing"},
    ]


def test_a_check_the_user_typed_with_an_areas_name_survives_saving_that_areas_tune(
    rpc: Rpc,
) -> None:
    rpc.call("bringing.add_check", {"check": "Sales: send me weekly numbers"})

    saved = rpc.call("bringing.add_check", {"check": "Deals over $50k", "area": "sales"})

    assert saved["standing_checks"] == [
        {"check": "Sales: send me weekly numbers", "area": None},
        {"check": "Deals over $50k", "area": "sales"},
    ]


def test_an_areas_check_is_removed_by_its_words_and_area(rpc: Rpc) -> None:
    rpc.call("bringing.add_check", {"check": "Watch Fieldline's pricing page"})
    rpc.call("bringing.add_check", {"check": "Watch Fieldline's pricing page", "area": "marketing"})

    removed = rpc.call(
        "bringing.remove_check", {"check": "Watch Fieldline's pricing page", "area": "marketing"}
    )

    assert removed["standing_checks"] == [{"check": "Watch Fieldline's pricing page", "area": None}]


def test_a_standing_check_holding_a_secret_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call(
            "bringing.add_check",
            {"check": "Watch the repo with ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3"},
        )

    assert refused.value.code == INVALID_PARAMS
    assert heartbeat_file.checks() == []


def test_a_correction_typed_to_you_is_stored_about_the_user(rpc: Rpc) -> None:
    written()

    page = rpc.call(
        "bringing.correct_lesson",
        {"line": CI, "words": "You leave CI mail from GitHub alone unless it blocks a deal."},
    )

    stored = "The user leaves CI mail from GitHub alone unless it blocks a deal."
    assert [line.words for line in lessons.read().lines][0] == stored
    first = page["lessons"][0]
    assert first["shown"] == "You leave CI mail from GitHub alone unless it blocks a deal."
    assert first["worded_by_user"] is True
    assert page["changes"][0]["op"] == "update" and page["changes"][0]["by"] == "page"


def test_a_kind_first_lesson_corrected_in_you_form_reads_back_as_typed(rpc: Rpc) -> None:
    podcasts = "Podcast guest invitations: bring them quietly; the user left all five."
    lessons.edit([Add("Bring less", podcasts, SEEN, "left")], by="review", now=AT, forgotten=no)
    typed = "Podcast guest invitations: bring them quietly; you never answer them."

    page = rpc.call("bringing.correct_lesson", {"line": podcasts, "words": typed})

    assert page["lessons"][0]["shown"] == typed
    assert [line.words for line in lessons.read().lines] == [
        "Podcast guest invitations: bring them quietly; the user never answers them."
    ]


def no(_: str) -> bool:
    return False


def test_a_removed_lesson_comes_back_with_undo_where_it_stood(rpc: Rpc) -> None:
    written()

    removed = rpc.call("bringing.remove_lesson", {"line": CI, "request_key": "k-remove"})
    assert [each["words"] for each in removed["lessons"]] == [ACME]
    change = removed["changes"][0]
    assert (change["op"], change["by"], change["shown"]) == (
        "remove",
        "page",
        "You leave CI failure mail from GitHub alone.",
    )
    assert [line.words for line in lessons.read().lines] == [ACME]

    undone = rpc.call("bringing.undo", {"change_id": change["id"]})

    assert [each["words"] for each in undone["lessons"]] == [CI, ACME]
    assert undone["changes"][0]["op"] == "undo"
    assert [each["undoable"] for each in undone["changes"][:2]] == [False, False]
    assert lessons.history()[-1].by == "page"


def test_a_lesson_change_atlas_cant_make_is_refused_in_words(rpc: Rpc) -> None:
    written()

    with pytest.raises(RpcError) as missing:
        rpc.call("bringing.remove_lesson", {"line": "Nothing like this"})
    with pytest.raises(RpcError) as twice:
        rpc.call("bringing.undo", {"change_id": "no-such-change"})

    assert missing.value.code == INVALID_PARAMS
    assert "LESSONS" not in missing.value.message
    assert twice.value.message == "That change can't be undone."
    assert len(lessons.read().lines) == 2


def test_last_weeks_changes_are_left_out(rpc: Rpc, clock: MovableClock) -> None:
    written()
    clock.now = datetime(2026, 11, 30, tzinfo=UTC)

    assert rpc.call("bringing.read")["changes"] == []


def test_a_lapsed_lesson_is_left_off_the_page_as_runs_no_longer_read_it(
    rpc: Rpc, clock: MovableClock
) -> None:
    written()
    clock.now = AT + timedelta(days=lessons.LAPSES_AFTER_DAYS)

    page = rpc.call("bringing.read")

    assert page["lessons"] == [], "no review has removed them, but no run reads them"
    assert len(lessons.read().lines) == 2
