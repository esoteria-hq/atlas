"""A routine watching a kind of change owns only that kind: a Slack routine watching new messages
owns a plain new message (which Slack sends with no subtype), and one watching edits owns edits."""

import json
from contextlib import closing

import pytest

from atlas.store import event_ownership, observations, routines
from atlas.store.db import connect


def _watching(kinds: list[str]) -> str:
    """A routine watching the Slack thread C0DEAL:1.0 for `kinds`; returns its id."""
    with closing(connect()) as database:
        trigger = {
            "kind": "event",
            "source": "slack.thread",
            "connection_id": "slack-1",
            "resource": "C0DEAL:1.0",
            "event_kinds": kinds,
        }
        return routines.save(
            database,
            routine_id=None,
            name="Deal channel",
            instruction="Follow the deal channel.",
            schedule=None,
            timezone="UTC",
            enabled=True,
            next_at=None,
            now=1.0,
            trigger_json=json.dumps(trigger),
        ).id


def _owners(version: str, subtype: str | None) -> list[str]:
    """Who owns a Slack change of the thread with `subtype`, as Atlas receives it."""
    with closing(connect()) as database:
        receipt = observations.receive(
            database,
            observations.Observation(
                "slack.thread", "slack-1", "C0DEAL:1.0", version, 2.0, {"subtype": subtype}
            ),
            2.0,
        )
        return [owner.routine_id for owner in event_ownership.owners(database, receipt.id)]


@pytest.mark.parametrize("kind", ["message", "new_message"])
def test_a_routine_watching_new_messages_owns_a_plain_new_message(kind: str) -> None:
    routine = _watching([kind])

    assert _owners("r1", None) == [routine]
    assert _owners("r2", "message_changed") == []


def test_a_routine_watching_edits_owns_an_edit_and_not_a_new_message() -> None:
    routine = _watching(["message_changed"])

    assert _owners("r1", None) == []
    assert _owners("r2", "message_changed") == [routine]


@pytest.mark.parametrize(
    ("sent_by", "matches"),
    [
        (["kofi@acme.com"], True),
        (["KOFI@ACME.COM"], True),
        (["acme.com"], True),
        (["@acme.com"], True),
        (["eu.acme.com"], False),
        (["Kofi"], True),
        (["kofi mensah"], True),
        (["Kofi Annan"], False),
        (["ofi"], False),
        (["globex.com", "Mensah"], True),
        (["priya@acme.com"], False),
        ([], False),
    ],
)
def test_who_a_message_is_from_is_matched_by_name_address_or_domain(
    sent_by: list[str], matches: bool
) -> None:
    assert event_ownership.sent_by_matches(sent_by, ["Kofi Mensah"], ["kofi@acme.com"]) is matches


def test_an_address_under_a_domain_is_at_that_domain() -> None:
    assert event_ownership.sent_by_matches(["acme.com"], [], ["kofi@eu.acme.com"])
    assert not event_ownership.sent_by_matches(["eu.acme.com"], [], ["kofi@acme.com"])


def test_a_mail_routine_narrowed_to_a_sender_owns_only_their_mail_in_first_discovery() -> None:
    from atlas.store import first_discovery

    with closing(connect()) as database:
        routines.save(
            database,
            routine_id=None,
            name="Kofi's mail",
            instruction="Summarise Kofi's mail.",
            schedule=None,
            timezone="UTC",
            enabled=True,
            next_at=None,
            now=1.0,
            trigger_json=json.dumps(
                {
                    "kind": "event",
                    "source": "mail.changed",
                    "connection_id": "google-1",
                    "sent_by": ["kofi@acme.com"],
                }
            ),
        )

        def owned(sender: str) -> bool:
            return first_discovery.owned_mail(database, "google-1", "t1", "m1", sender)

        assert owned("Kofi Mensah <kofi@acme.com>")
        assert not owned("Buyer <buyer@globex.com>")
