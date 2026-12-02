"""The user's own words for speech to text: the names on their connected accounts, then the people
in their Rolodex most recently in touch first, each with their company, then the other companies."""

import datetime
from collections.abc import Callable
from contextlib import closing
from typing import Any

import pytest
import yaml

from atlas import paths
from atlas.store import db, rolodex_page_index
from atlas.store.connections import save_connection
from atlas.voice.vocabulary import UserVocabulary, meeting_words
from atlas.workspace import Workspace
from tests.store.rolodex_page_records import company, keep, person


def test_names_come_from_connected_accounts_then_people_last_in_touch_first() -> None:
    with closing(db.connect()) as database:
        save_connection(
            database,
            provider="google",
            address="maya@northwind.io",
            name="Maya Patel",
            scopes=(),
            now=0,
        )
        save_connection(
            database,
            provider="slack",
            address="maya@northwind.io",
            name="maya@northwind.io",
            scopes=(),
            now=0,
            workspace=Workspace(id="T1", name="Northwind", address="northwind.slack.com"),
        )
    keep(
        company("Acme Corp"),
        company("Globex"),
        company("Initech"),
        person(
            "Priya Shah",
            "priya@acme.com",
            company="companies/acme-corp",
            last_touch=datetime.date(2026, 10, 1),
        ),
        person(
            "Tomasz Wiśniewski",
            "tomasz@globex.com",
            company="companies/globex",
            last_touch=datetime.date(2026, 10, 20),
        ),
        person("Sam Okafor", "sam@example.com"),
    )

    assert UserVocabulary()() == (
        "Maya Patel",
        "Northwind",
        "Tomasz Wiśniewski",
        "Globex",
        "Priya Shah",
        "Acme Corp",
        "Sam Okafor",
        "Initech",
    )


def test_a_meetings_words_are_its_people_then_the_users_own_then_its_peoples_colleagues() -> None:
    paths.config_file().write_text("voice:\n  keyterms: [Esoteria Atlas]\n")
    with closing(db.connect()) as database:
        save_connection(
            database,
            provider="google",
            address="maya@northwind.io",
            name="Maya Patel",
            scopes=(),
            now=0,
        )
    keep(
        company("Acme Corp"),
        company("Globex"),
        person("Priya Shah", "priya@acme.com", company="companies/acme-corp"),
        person("Dana Lee", "dana@acme.com", company="companies/acme-corp"),
        person("Tomasz Wiśniewski", "tomasz@globex.com", company="companies/globex"),
        person("Sam Okafor", "sam@example.com"),
        person(
            "Kim Park",
            "kim@globex.com",
            company="companies/globex",
            left_out={"by": "them", "source": "chat", "why": "asked not to be contacted"},
        ),
        company("Initech"),
        person("Bill Lumbergh", "bill@initech.com", company="companies/initech"),
        person(
            "Saoirse Dunleavy",
            "saoirse@acme.com",
            company="companies/acme-corp",
            last_touch=datetime.date(2026, 10, 1),
        ),
        person(
            "Lena Brandt",
            "lena@acme.com",
            company="companies/acme-corp",
            last_touch=datetime.date(2026, 10, 20),
        ),
    )
    meeting = {
        "organizer": "tomasz@globex.com",
        "attendees": [
            "maya@northwind.io",
            "priya@acme.com",
            "kim@globex.com",
            "stranger@nowhere.io",
            "dana@acme.com",
            "tomasz@globex.com",
        ],
    }

    assert meeting_words(meeting) == (
        "Tomasz Wiśniewski",
        "Globex",
        "Priya Shah",
        "Acme Corp",
        "Dana Lee",
        "Esoteria Atlas",
        "Maya Patel",
        "Lena Brandt",
        "Saoirse Dunleavy",
    )


def test_a_meeting_no_one_is_known_in_hears_only_the_users_own_words() -> None:
    paths.config_file().write_text("voice:\n  keyterms: [Esoteria Atlas]\n")
    keep(person("Sam Okafor", "sam@example.com"))

    assert meeting_words({"organizer": "", "attendees": ["stranger@nowhere.io"]}) == (
        "Esoteria Atlas",
    )


def test_a_meetings_words_need_only_the_users_keyterms_not_the_speech_to_text_model() -> None:
    models = yaml.safe_load(paths.models_file().read_text())
    del models["stt"]
    paths.models_file().write_text(yaml.safe_dump(models))
    paths.config_file().write_text("voice:\n  keyterms: [Esoteria Atlas]\n")

    assert meeting_words({"organizer": "", "attendees": []}) == ("Esoteria Atlas",)


def test_keyterms_that_arent_a_list_of_words_give_none() -> None:
    paths.config_file().write_text("voice: on\n")
    assert meeting_words({"organizer": "", "attendees": []}) == ()

    paths.config_file().write_text("voice:\n  keyterms: 5\n")
    assert meeting_words({"organizer": "", "attendees": []}) == ()


def test_a_meeting_opens_the_rolodex_once_however_many_people_attend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    keep(
        company("Acme Corp"),
        *(
            person(f"Person {n}", f"p{n}@acme.com", company="companies/acme-corp")
            for n in range(20)
        ),
    )
    opens = [0]
    real: Callable[..., Any] = rolodex_page_index.open_index

    def counting(*args: Any, **kwargs: Any) -> Any:
        opens[0] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(rolodex_page_index, "open_index", counting)

    words = meeting_words(
        {"organizer": "p0@acme.com", "attendees": [f"p{n}@acme.com" for n in range(20)]}
    )

    assert words[:3] == ("Person 0", "Acme Corp", "Person 1")
    assert opens[0] == 1


def test_people_the_rolodex_leaves_out_are_never_named() -> None:
    keep(
        person("Priya Shah", "priya@acme.com"),
        person(
            "Dana Kim",
            "dana@example.com",
            left_out={"by": "them", "source": "chat", "why": "asked not to be contacted"},
        ),
    )

    assert UserVocabulary()() == ("Priya Shah",)


def test_a_new_page_is_heard_on_the_next_take() -> None:
    vocabulary = UserVocabulary()
    keep(person("Priya Shah", "priya@acme.com"))
    assert vocabulary() == ("Priya Shah",)

    keep(person("Lena Brandt", "lena@acme.com", last_touch=datetime.date(2026, 10, 24)))

    assert vocabulary() == ("Lena Brandt", "Priya Shah")


def test_before_the_rolodex_exists_only_account_names_are_used_and_no_rolodex_is_made() -> None:
    assert UserVocabulary()() == ()
    assert not paths.rolodex_dir().exists()
