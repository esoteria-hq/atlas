"""Promises reach proactive Atlas from the Rolodex's pages: each item of a person's `owes` is
observed once per version."""

import sqlite3
from pathlib import Path

import pytest

from atlas.store import observations, promise_observations, rolodex_page_index
from tests.store.rolodex_page_records import keep, note, person

NOW = 1791558000.0
PRICING = {
    "who": "user",
    "what": "Send pricing",
    "due": "2026-10-25",
    "source": "raw/2026/10/gm-1.md",
}
DECK = {"who": "them", "what": "Share the deck", "source": "raw/2026/10/gm-2.md"}
NOTE = '# Email, 21 Oct\n\nDan: "Could you send the pricing by Friday?" (Gmail 18c2)\n'


def pending(database: sqlite3.Connection) -> list[observations.Observation]:
    return promise_observations.pending_promises(database, NOW)


def observe(database: sqlite3.Connection) -> list[tuple[str, str]]:
    found = pending(database)
    for observation in found:
        observations.receive(database, observation, NOW)
    return [(o.resource, o.version) for o in found]


def test_a_promise_on_a_page_is_observed_once_with_its_source_note(
    database: sqlite3.Connection,
) -> None:
    keep(note("raw/2026/10/gm-1.md", NOTE), person("Dan Reyes", "dan@acme.com", owes=[PRICING]))

    [observation] = pending(database)

    assert (observation.source, observation.connection_id) == ("atlas.commitment", "local")
    assert observation.resource == "people/dan-reyes.md#Send pricing"
    assert observation.context["promise"] == {
        "resource": "people/dan-reyes.md#Send pricing",
        "page": "people/dan-reyes.md",
        "person": "Dan Reyes",
        "who": "user",
        "what": "Send pricing",
        "due": "2026-10-25",
        "source": "raw/2026/10/gm-1.md",
        "state": "open",
    }
    assert observation.context["source_note"] == NOTE
    assert promise_observations.is_current(database, observation)
    observe(database)
    assert pending(database) == []


def test_a_changed_promise_is_observed_again_and_the_old_version_is_out_of_date(
    database: sqlite3.Connection,
) -> None:
    keep(person("Dan Reyes", "dan@acme.com", owes=[PRICING]))
    [(_, first)] = observe(database)
    old = observations.Observation("atlas.commitment", "local", "people/dan-reyes.md#Send pricing",
                                   first, NOW, {})  # fmt: skip

    keep(person("Dan Reyes", "dan@acme.com", owes=[{**PRICING, "due": "2026-10-28"}]))

    [(resource, second)] = observe(database)
    assert (resource, second != first) == ("people/dan-reyes.md#Send pricing", True)
    assert not promise_observations.is_current(database, old)
    assert promise_observations.current_context(old) is None


def test_a_followed_promise_that_leaves_its_page_is_observed_closed_once(
    database: sqlite3.Connection,
) -> None:
    keep(person("Dan Reyes", "dan@acme.com", owes=[PRICING, DECK]))
    observe(database)

    keep(person("Dan Reyes", "dan@acme.com", owes=[DECK]))

    [closed] = pending(database)
    assert closed.resource == "people/dan-reyes.md#Send pricing"
    assert closed.version.startswith("closed:")
    assert closed.context["promise"] == {
        "resource": "people/dan-reyes.md#Send pricing",
        "page": "people/dan-reyes.md",
        "person": "Dan Reyes",
        "what": "Send pricing",
        "state": "closed",
    }
    assert promise_observations.is_current(database, closed)
    observe(database)
    assert pending(database) == []


def test_a_promise_settled_by_its_outcome_starts_nothing_when_it_leaves(
    database: sqlite3.Connection,
) -> None:
    keep(person("Dan Reyes", "dan@acme.com", owes=[PRICING]))
    observe(database)

    promise_observations.settle(
        database, "people/dan-reyes.md#Send pricing", "fulfilled", "Pricing went Friday.", NOW
    )
    keep(person("Dan Reyes", "dan@acme.com"))

    assert pending(database) == []


def test_a_promise_never_followed_or_kept_before_the_pages_closes_nothing(
    database: sqlite3.Connection,
) -> None:
    observations.receive(
        database, observations.Observation("atlas.commitment", "local", "k_old", "1", NOW, {}), NOW
    )
    keep(person("Dan Reyes", "dan@acme.com", owes=[PRICING]))
    keep(person("Dan Reyes", "dan@acme.com"))

    assert pending(database) == []


def test_only_a_promise_in_touch_or_due_this_month_is_followed(
    database: sqlite3.Connection,
) -> None:
    keep(
        person("Dan Reyes", "dan@acme.com", owes=[DECK], last_touch="2026-10-01"),
        person("Ana Ruiz", "ana@acme.com", owes=[DECK], last_touch="2026-08-01"),
        person("Kai Moto", "kai@acme.com", owes=[{**DECK, "due": "2026-09-20"}]),
        person("Old Due", "old@acme.com", owes=[{**DECK, "due": "2026-08-20"}]),
        person("Sam Lee", "sam@acme.com", owes=[DECK]),
    )

    assert sorted(o.resource for o in pending(database)) == [
        "people/dan-reyes.md#Share the deck",
        "people/kai-moto.md#Share the deck",
    ]


def test_a_promise_back_on_its_page_after_it_left_is_followed_again(
    database: sqlite3.Connection,
) -> None:
    keep(person("Dan Reyes", "dan@acme.com", owes=[PRICING]))
    observe(database)
    keep(person("Dan Reyes", "dan@acme.com", owes=[]))
    observe(database)

    keep(person("Dan Reyes", "dan@acme.com", owes=[PRICING]))

    [again] = pending(database)
    assert again.resource == "people/dan-reyes.md#Send pricing"
    assert promise_observations.is_current(database, again)
    assert promise_observations.current_context(again) is not None
    observe(database)
    assert pending(database) == []


def test_a_promise_is_found_on_its_own_page() -> None:
    keep(person("Dan Reyes", "dan@acme.com", owes=[PRICING]))

    found = promise_observations.owed("people/dan-reyes.md#Send pricing")

    assert found is not None and found.what == "Send pricing"
    assert promise_observations.owed("people/nobody.md#Send pricing") is None


def test_unchanged_rolodex_does_not_reopen_index_on_repeated_promise_checks(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    keep(person("Dan Reyes", "dan@acme.com", owes=[PRICING]))
    observe(database)

    opened: list[Path] = []
    real = rolodex_page_index.open_index

    def counted(file: Path) -> sqlite3.Connection:
        opened.append(file)
        return real(file)

    monkeypatch.setattr(rolodex_page_index, "open_index", counted)

    assert [pending(database) for _ in range(5)] == [[] for _ in range(5)]
    assert opened == []

    keep(person("Dan Reyes", "dan@acme.com", owes=[{**PRICING, "due": "2026-10-29"}]))
    opened.clear()

    [updated] = pending(database)
    assert updated.resource == "people/dan-reyes.md#Send pricing"
    assert len(opened) == 1


def test_a_persisted_promise_whose_raw_source_lacks_md_still_observes(
    database: sqlite3.Connection,
) -> None:
    from atlas import paths
    from atlas.store import rolodex_pages

    keep(note("raw/2026/10/gm-1.md", NOTE), person("Dan Reyes", "dan@acme.com", owes=[PRICING]))
    page_file = paths.rolodex_dir() / "people/dan-reyes.md"
    page_file.write_text(
        page_file.read_text().replace("raw/2026/10/gm-1.md", "raw/2026/10/gm-1"),
        encoding="utf-8",
    )
    keep(note("raw/2026/10/gm-other.md", "other"))
    rolodex_pages.rebuild_index()

    [observation] = pending(database)

    assert observation.resource == "people/dan-reyes.md#Send pricing"
    assert observation.context["source_note"] == NOTE


def test_a_persisted_promise_with_an_unreadable_raw_source_does_not_crash(
    database: sqlite3.Connection,
) -> None:
    from atlas import paths
    from atlas.store import rolodex_pages

    keep(person("Dan Reyes", "dan@acme.com", owes=[PRICING]))
    page_file = paths.rolodex_dir() / "people/dan-reyes.md"
    page_file.write_text(
        page_file.read_text().replace("raw/2026/10/gm-1.md", "raw/not-a-note"),
        encoding="utf-8",
    )
    keep(note("raw/2026/10/gm-other.md", "other"))
    rolodex_pages.rebuild_index()

    [observation] = pending(database)

    assert observation.resource == "people/dan-reyes.md#Send pricing"
    assert observation.context["source_note"] is None
