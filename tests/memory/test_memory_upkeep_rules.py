"""The memory writer's rules for what the memory upkeep learned (`atlas.memory.upkeep`)."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from atlas.memory import learnings, log, rep_word
from atlas.memory.daily import Said
from atlas.memory.layout import Line
from atlas.memory.store import MemoryStore, prompt_blocks
from atlas.memory.upkeep import Kind, Learning, apply, may_change
from tests.fakes.clock import MovableClock


def no_vault(_: list[str]) -> None:
    return None


KOLKATA = ZoneInfo("Asia/Kolkata")
# When the user's changes in these tests happen: after every day `_said` gives.
AT = datetime(2026, 11, 1, 12, tzinfo=KOLKATA)
CLOCK = MovableClock(AT)


def _said(words: str, message: int, day: int, *, inferred: bool = False) -> Said:
    return Said(
        "chat",
        words,
        str(message),
        "s-1",
        datetime(2026, 10, day, 10, tzinfo=KOLKATA),
        inferred=inferred,
    )


def _at(day: int, hour: int) -> datetime:
    return datetime(2026, 10, day, hour, tzinfo=KOLKATA)


def _learning(line: str, said: Said, *, replaces: str | None = None) -> Learning:
    change = "add" if replaces is None else "update"
    return Learning("about_user", "always", change, line, "notes", replaces, said)


def test_the_users_correction_overwrites_a_line_atlas_inferred() -> None:
    apply(
        [
            _learning(
                "Sells mostly to fintech startups",
                _said("our fintech clients", 1, 9, inferred=True),
            )
        ],
        kept_out=no_vault,
        clock=CLOCK,
    )

    outcome = apply(
        [
            _learning(
                "Sells mostly to hospitals",
                _said("we sell to hospitals, not fintech", 2, 9),
                replaces="Sells mostly to fintech",
            )
        ],
        kept_out=no_vault,
        clock=CLOCK,
    )

    assert outcome == ["updated"]
    assert MemoryStore().entries("user") == ["Sells mostly to hospitals"]


def test_an_inference_never_overwrites_what_the_user_said_outright_even_when_newer() -> None:
    apply(
        [_learning("Sells mostly to hospitals", _said("we sell to hospitals", 1, 8))],
        kept_out=no_vault,
        clock=CLOCK,
    )

    outcome = apply(
        [
            _learning(
                "Sells mostly to fintech startups",
                _said("the fintech one", 2, 9, inferred=True),
                replaces="Sells mostly to hospitals",
            )
        ],
        kept_out=no_vault,
        clock=CLOCK,
    )

    assert outcome == ["left"]
    assert MemoryStore().entries("user") == ["Sells mostly to hospitals"]


def test_an_earlier_message_the_same_day_never_overwrites_a_later_one() -> None:
    apply(
        [_learning("Lives in Delhi", _said("I live in Delhi now", 7, 9))],
        kept_out=no_vault,
        clock=CLOCK,
    )

    outcome = apply(
        [_learning("Lives in Pune", _said("I'm in Pune", 5, 9), replaces="Lives in Delhi")],
        kept_out=no_vault,
        clock=CLOCK,
    )

    assert outcome == ["left"]
    assert MemoryStore().entries("user") == ["Lives in Delhi"]


def test_the_same_day_is_ordered_by_the_time_each_was_said_whatever_its_source() -> None:
    edited = Said("what_atlas_knows", "Lives in Delhi", None, None, _at(9, 11))
    apply([_learning("Lives in Delhi", edited)], kept_out=no_vault, clock=CLOCK)
    chat = Said("chat", "I'm in Pune", "5", "s-1", _at(9, 10))
    sent = Said("email", "I'm in Pune", "msg-1a2b", None, _at(9, 9))
    noon = Said("email", "I've moved to Mumbai", "msg-3c4d", None, _at(9, 12))

    outcomes = apply(
        [
            _learning("Lives in Pune", chat, replaces="Lives in Delhi"),
            _learning("Lives in Pune since Oct", sent, replaces="Lives in Delhi"),
            _learning("Lives in Mumbai", noon, replaces="Lives in Delhi"),
        ],
        kept_out=no_vault,
        clock=CLOCK,
    )

    assert outcomes == ["left", "left", "updated"]
    assert MemoryStore().entries("user") == ["Lives in Mumbai"]


def test_a_line_whose_evidence_holds_no_time_is_still_ordered_by_its_message() -> None:
    kept_before = Line(
        "notes", "Lives in Delhi", " on=2026-10-09 in=chat by=you learning=lrn_1 message=7 "
    )

    assert may_change(kept_before, _said("I'm in Pune", 5, 9)) is False
    assert may_change(kept_before, _said("I'm in Pune", 9, 9)) is True
    assert may_change(kept_before, Said("email", "Pune", "msg-1a2b", None, _at(9, 8))) is True


def test_a_new_value_of_a_one_line_field_updates_it_under_the_same_rule() -> None:
    name = Learning("about_user", "always", "add", "Rowan", "name", None, _said("I'm Rowan", 1, 8))
    apply([name], kept_out=no_vault, clock=CLOCK)

    newer = Learning("about_user", "always", "add", "Viv", "name", None, _said("I'm Viv", 2, 9))
    older = Learning("about_user", "always", "add", "V.", "name", None, _said("V.", 1, 7))

    assert apply([newer, older], kept_out=no_vault, clock=CLOCK) == ["updated", "left"]
    assert MemoryStore().entries("user") == ["Name: Viv"]


def test_each_learning_in_one_batch_is_logged_at_its_own_time() -> None:
    ticks = iter(AT + timedelta(seconds=second) for second in range(10))
    batch = [
        _learning("Lives in Pune", _said("I live in Pune", 1, 8)),
        _learning("Sells to hospitals", _said("we sell to hospitals", 2, 8)),
    ]

    assert apply(batch, kept_out=no_vault, clock=lambda: next(ticks)) == ["added", "added"]

    changes = log.read()
    assert changes is not None
    first, second = [change.at for change in changes if change.op == "add"]
    assert first < second


def test_the_prompt_says_a_line_was_inferred() -> None:
    apply(
        [
            _learning(
                "Works late on Fridays", _said("sending this at 11pm again", 1, 30, inferred=True)
            )
        ],
        kept_out=no_vault,
        clock=CLOCK,
    )

    [block] = prompt_blocks()

    assert "Works late on Fridays (inferred from what you said in chat, Oct 30, 2026)" in block


def test_a_learning_on_something_the_user_forgot_is_kept_nowhere() -> None:
    said = _said("Priya is moving to Lisbon", 3, 9)
    kinds: tuple[Kind, ...] = ("fact", "heard", "about_someone_else")
    for kind in kinds:
        learned = Learning(kind, "always", "add", "Priya is moving to Lisbon", "facts", None, said)

        outcome = apply(
            [learned], forgotten=lambda text: "Lisbon" in text, kept_out=no_vault, clock=CLOCK
        )

        assert outcome == ["forgotten"]
    assert MemoryStore().entries("memory") == []
    assert learnings.search("Lisbon", 20, forgotten=lambda _: False) == []


def test_a_name_is_kept_only_when_the_user_stated_it() -> None:
    def named(line: str, said: Said) -> Learning:
        return Learning("about_user", "always", "add", line, "what_to_call_them", None, said)

    outcome = apply(
        [
            named("Dana", _said("send the note Dana drafted", 1, 9, inferred=True)),
            named("Dana", _said("sign the note from me as usual", 2, 9)),
        ],
        kept_out=no_vault,
        clock=CLOCK,
    )
    assert outcome == ["refused", "refused"]
    assert MemoryStore().entries("user") == []

    assert apply(
        [named("Dana", _said("Call me Dana from now on", 3, 9))], kept_out=no_vault, clock=CLOCK
    ) == ["added"]
    assert MemoryStore().entries("user") == ["What to call them: Dana"]


def test_a_retirement_is_never_recalled_as_a_fact_the_user_just_said() -> None:
    pro = "Sells a Pro plan at $50 a seat"
    apply(
        [Learning("fact", "always", "add", pro, "facts", None, _said("Pro is $50 a seat", 1, 9))],
        kept_out=no_vault,
        clock=CLOCK,
    )
    dropped = _said("we dropped the Pro plan last week", 2, 12)
    retired = Learning("fact", "always", "retire", pro, "facts", pro, dropped)

    assert apply([retired], kept_out=no_vault, clock=CLOCK) == ["retired"]
    assert apply([retired], kept_out=no_vault, clock=CLOCK) == ["left"]

    assert MemoryStore().entries("memory") == []
    recalled = learnings.search("Pro plan", 20, forgotten=lambda _: False)
    assert [(fact["words"], fact.get("removed")) for fact in recalled] == [
        ("Pro is $50 a seat", True)
    ]


def test_a_fact_goes_to_how_you_sell_only_when_its_line_starts_with_one_of_its_labels() -> None:
    def fact(line: str, message: int) -> Learning:
        said = _said("we sell payroll software to hospitals", message, 9)
        return Learning("fact", "always", "add", line, "how_you_sell", None, said)

    outcome = apply(
        [
            fact("Sells payroll software to mid-market hospitals", 1),
            fact("What we sell: payroll software", 2),
        ],
        kept_out=no_vault,
        clock=CLOCK,
    )

    assert outcome == ["added", "added"]
    assert [(line.section, line.text) for line in MemoryStore().lines("memory") or []] == [
        ("facts", "Sells payroll software to mid-market hospitals"),
        ("how_you_sell", "What we sell: payroll software"),
    ]


LONDON = ZoneInfo("Europe/London")


def test_words_said_later_change_a_line_though_the_users_time_zone_put_them_a_day_earlier() -> None:
    in_delhi = Said(
        "chat", "I live in Delhi", "7", "s-1", datetime(2026, 11, 10, 0, 30, tzinfo=KOLKATA)
    )
    apply([_learning("Lives in Delhi", in_delhi)], kept_out=no_vault, clock=CLOCK)
    in_pune = Said("chat", "I moved to Pune", "9", "s-1", datetime(2026, 11, 9, 21, tzinfo=LONDON))

    outcome = apply(
        [_learning("Lives in Pune", in_pune, replaces="Lives in Delhi")],
        kept_out=no_vault,
        clock=CLOCK,
    )

    assert outcome == ["updated"]
    assert MemoryStore().entries("user") == ["Lives in Pune"]


def test_words_said_earlier_never_change_a_line_though_their_time_zone_put_them_a_day_later() -> (
    None
):
    in_pune = Said("chat", "I moved to Pune", "9", "s-1", datetime(2026, 11, 9, 21, tzinfo=LONDON))
    apply([_learning("Lives in Pune", in_pune)], kept_out=no_vault, clock=CLOCK)
    emailed = datetime(2026, 11, 10, 0, 30, tzinfo=KOLKATA)
    in_delhi = Said("email", "I live in Delhi", "msg-1a2b", None, emailed)

    outcome = apply(
        [_learning("Lives in Delhi", in_delhi, replaces="Lives in Pune")],
        kept_out=no_vault,
        clock=CLOCK,
    )

    assert outcome == ["left"]
    assert MemoryStore().entries("user") == ["Lives in Pune"]


def _hours_from_now(hours: int, words: str, message: int) -> Said:
    return Said("chat", words, str(message), "s-1", AT + timedelta(hours=hours))


def test_a_line_the_user_removed_is_learned_again_only_from_what_they_say_after_removing_it() -> (
    None
):
    apply(
        [_learning("Lives in Pune", _hours_from_now(-3, "I live in Pune now", 1))],
        kept_out=no_vault,
        clock=CLOCK,
    )
    rep_word.remove_line("about", "Lives in Pune", kept_out=no_vault, at=AT)
    before = _learning("Is living in Pune", _hours_from_now(-2, "as I said, living in Pune", 2))

    assert apply([before], kept_out=no_vault, clock=CLOCK) == ["taken_out"]
    assert MemoryStore().entries("user") == []
    assert learnings.search("living", 20, forgotten=lambda _: False) == []

    again = _learning("Lives in Pune", _hours_from_now(1, "I do live in Pune", 3))

    assert apply([again], kept_out=no_vault, clock=CLOCK) == ["added"]
    assert MemoryStore().entries("user") == ["Lives in Pune"]


def test_undo_of_the_users_remove_lets_the_upkeep_update_the_line_again() -> None:
    apply(
        [_learning("Lives in Delhi", _hours_from_now(-3, "I live in Delhi", 1))],
        kept_out=no_vault,
        clock=CLOCK,
    )
    undo = rep_word.remove_line("about", "Lives in Delhi", kept_out=no_vault, at=AT)
    assert undo is not None
    moved = _learning(
        "Lives in Pune since Nov 2026; Delhi before",
        _hours_from_now(-2, "I moved to Pune", 2),
        replaces="Lives in Delhi",
    )
    assert apply([moved], kept_out=no_vault, clock=CLOCK) == ["taken_out"]

    rep_word.restore(undo, kept_out=no_vault, at=AT)

    assert apply([moved], kept_out=no_vault, clock=CLOCK) == ["updated"]
    assert MemoryStore().entries("user") == ["Lives in Pune since Nov 2026; Delhi before"]


def _preference(line: str, said: Said) -> Learning:
    return Learning("preference", "always", "add", line, "preferences", None, said)


def test_a_preference_that_says_only_how_much_atlas_brings_is_left_for_the_level() -> None:
    general = _preference("Wants Atlas quieter.", _said("You're bringing me too much", 1, 3))
    from_general_words = _preference("Prefers a calm feed.", _said("bring me less stuff", 2, 3))
    named = _preference(
        "Doesn't want to hear about podcast invitations.",
        _said("stop telling me about podcast invitations", 3, 3),
    )

    assert apply([general, from_general_words, named], kept_out=no_vault, clock=CLOCK) == [
        "the_level",
        "the_level",
        "added",
    ]
    assert MemoryStore().entries("memory") == ["Doesn't want to hear about podcast invitations."]
