"""Saved results: kept whole in the session's own folder, wrapped so every character can be read,
searched by phrase, and gone with the session or after 7 unused days."""

import os

import pytest

from atlas import paths
from atlas.store import saved_results
from atlas.store.saved_results import LINE_CHARS, STORED_CHARS, BadPattern, Hit, NotSaved

NOW = 1_791_558_000.0
DAY = 24 * 60 * 60


def test_a_saved_result_reads_back_line_by_line() -> None:
    saved = saved_results.save("s1", "acme.com/pricing", "Pricing\nTeam: $40\nEnterprise", now=NOW)

    assert saved.name.startswith("acme-com-pricing-")
    assert saved_results.lines("s1", saved.name) == ("Pricing", "Team: $40", "Enterprise")
    assert saved.chars == len("Pricing\nTeam: $40\nEnterprise")


def test_new_text_under_the_same_title_never_changes_an_earlier_result() -> None:
    first = saved_results.save("s1", "terminal: make report", "old", now=NOW)
    second = saved_results.save("s1", "terminal: make report", "new", now=NOW)
    again = saved_results.save("s1", "terminal: make report", "new", now=NOW)

    assert first.name != second.name
    assert again.name == second.name
    assert saved_results.lines("s1", first.name) == ("old",)
    assert saved_results.lines("s1", second.name) == ("new",)


def test_a_line_too_long_to_read_is_wrapped_at_a_space_and_nothing_is_lost() -> None:
    words = " ".join(f"word{n}" for n in range(1_000))

    saved = saved_results.save("s1", "minified", words, now=NOW)

    assert all(len(line) <= LINE_CHARS for line in saved.lines)
    assert len(saved.lines) > 1
    assert "".join(saved.lines) == words
    assert all(line.endswith(" ") for line in saved.lines[:-1])


def test_a_line_with_no_space_is_cut_at_the_limit() -> None:
    saved = saved_results.save("s1", "blob", "x" * (LINE_CHARS * 2 + 5), now=NOW)

    assert [len(line) for line in saved.lines] == [LINE_CHARS, LINE_CHARS, 5]


def test_a_huge_result_keeps_its_start_and_says_how_much_more_there_was() -> None:
    saved = saved_results.save("s1", "huge", "a" * (STORED_CHARS + 10), now=NOW)

    assert (
        saved.lines[-1]
        == f"[Atlas kept the first {STORED_CHARS:,} characters; 10 more weren't kept.]"
    )


def test_another_session_sees_nothing_of_this_ones_results() -> None:
    saved = saved_results.save("s1", "acme.com/pricing", "Pricing", now=NOW)

    assert saved_results.names("s2") == []
    with pytest.raises(NotSaved, match="Nothing is saved in this session yet"):
        saved_results.lines("s2", saved.name)


@pytest.mark.parametrize("name", ["../../atlas", "/etc/passwd", "..", "credentials", ""])
def test_a_name_the_session_has_nothing_saved_as_is_refused(name: str) -> None:
    saved_results.save("s1", "acme.com/pricing", "Pricing", now=NOW)

    with pytest.raises(NotSaved, match="Saved: acme-com-pricing-"):
        saved_results.lines("s1", name)


def test_a_session_id_never_names_a_folder_outside_the_saved_folder() -> None:
    saved_results.save("../../escape", "page", "text", now=NOW)

    (folder,) = paths.saved_dir().iterdir()
    assert folder.parent == paths.saved_dir()


def test_search_ignores_case_and_finds_a_match_across_a_line_break() -> None:
    saved = saved_results.save(
        "s1", "acme team", "Our people\nPriya Rao, Head of\nSales\nMarco, head of sales", now=NOW
    )

    hits = saved_results.search("s1", r"head\s+of\s+sales")

    assert hits == [Hit(saved.name, 2, 3), Hit(saved.name, 4, 4)]


def test_search_finds_one_place_per_line() -> None:
    saved = saved_results.save("s1", "pricing", "Price: $40, pricing page\nnothing\nCost", now=NOW)

    assert saved_results.search("s1", "pric|cost") == [
        Hit(saved.name, 1, 1),
        Hit(saved.name, 3, 3),
    ]


def test_search_looks_in_every_saved_result_or_only_those_named() -> None:
    pricing = saved_results.save("s1", "pricing", "renewal in March", now=NOW)
    contract = saved_results.save("s1", "contract", "Renewal: automatic", now=NOW)

    assert {hit.name for hit in saved_results.search("s1", "renewal")} == {
        pricing.name,
        contract.name,
    }
    assert saved_results.search("s1", "renewal", [contract.name]) == [Hit(contract.name, 1, 1)]


def test_forget_deletes_the_sessions_saved_results() -> None:
    saved = saved_results.save("s1", "pricing", "text", now=NOW)
    kept = saved_results.save("s2", "pricing", "text", now=NOW)

    saved_results.forget("s1")

    assert saved_results.names("s1") == []
    assert saved_results.names("s2") == [kept.name]
    assert saved.name == kept.name


def test_a_saved_result_lives_as_long_as_its_session() -> None:
    saved_results.save("old", "page", "text", now=NOW - 400 * DAY)

    saved_results.save("now", "page", "text", now=NOW)

    assert saved_results.names("old") != []
    saved_results.forget("old")
    assert saved_results.names("old") == []


def test_the_folder_is_the_profile_users_alone() -> None:
    saved_results.save("s1", "page", "text", now=NOW)

    (folder,) = paths.saved_dir().iterdir()
    assert os.stat(folder).st_mode & 0o077 == 0


def test_a_pattern_finds_what_has_a_shape_rather_than_set_words() -> None:
    saved = saved_results.save(
        "s1", "acme team", "Priya Rao <priya@acme.com>\nno address here\nraj.k@acme.co.uk", now=NOW
    )

    hits = saved_results.search("s1", r"[\w.+-]+@[\w-]+\.[\w.]+")

    assert hits == [Hit(saved.name, 1, 1), Hit(saved.name, 3, 3)]


def test_a_pattern_keeps_its_own_alternatives_and_ignores_case() -> None:
    saved = saved_results.save("s1", "pricing", "TEAM: $40\nnothing\nEnterprise: $1,200", now=NOW)

    assert saved_results.search("s1", r"team|enterprise") == [
        Hit(saved.name, 1, 1),
        Hit(saved.name, 3, 3),
    ]


def test_a_pattern_that_isnt_one_is_refused_in_words() -> None:
    saved_results.save("s1", "pricing", "Team: $40", now=NOW)

    with pytest.raises(BadPattern, match="isn't a valid regular expression"):
        saved_results.search("s1", "price(")


def test_a_search_that_takes_too_long_is_stopped() -> None:
    saved_results.save("s1", "page", "x" * 5_000, now=NOW)

    with pytest.raises(BadPattern, match="took too long and was stopped"):
        saved_results.search("s1", r"(x+x+)+y", seconds=0.2)
