"""An Open item refused for its fields says every problem at once, so one corrected call works."""

from contextlib import closing

import pytest

from atlas.store import observations, open_items
from atlas.store.db import connect
from tests.store.work_origins import NOW, asked

GOAL = {
    "goal_key": "replace-the-venue",
    "text": "Replace the cancelled venue.",
    "done_when": "A new venue is confirmed.",
    "next": "Shortlist venues.",
    "waiting_on": "user",
}


def test_an_add_missing_several_fields_names_them_all_and_saves_nothing() -> None:
    with closing(connect()) as database:
        task = asked(database, "Handle the venue", now=NOW)
        with pytest.raises(ValueError) as refused:
            open_items.add(database, dict(GOAL), evidence="", task_id=task.id, now=NOW)
        message = str(refused.value)
        # An active item may wait for news without a check (.scratch/proactivity/spec.md).
        assert "check_at" not in message
        assert "Provide nonempty evidence" in message
        with pytest.raises(ValueError) as stopped:
            open_items.add(
                database,
                {**GOAL, "monitoring": "stopped"},
                evidence="",
                task_id=task.id,
                now=NOW,
            )
        assert "inactive_reason" in str(stopped.value)
        assert "evidence" in str(stopped.value)
        assert open_items.read(database, query="", offset=0, limit=50)["items"] == []


def test_an_add_with_every_field_succeeds_in_one_call() -> None:
    with closing(connect()) as database:
        task = asked(database, "Handle the venue", now=NOW)
        item = open_items.add(
            database,
            {**GOAL, "check_at": NOW + 3600},
            evidence="The user said the venue cancelled.",
            task_id=task.id,
            now=NOW,
        )
        assert item.monitoring == "active"


def test_a_check_from_a_signed_webhook_keeps_following_without_an_app_account() -> None:
    with closing(connect()) as database:
        task = asked(database, "Handle the venue", now=NOW)
        item = open_items.add(
            database,
            {**GOAL, "check_at": NOW + 3600},
            evidence="The user said the venue cancelled.",
            task_id=task.id,
            now=NOW,
        )
        receipt = observations.receive(
            database,
            observations.Observation(
                "custom.webhook", "", "venue", "signed-delivery", NOW, {"route": "venue-route"}
            ),
            NOW,
        )
        database.execute(
            "UPDATE proactive_observations SET task_id=?,admitted=1 WHERE id=?",
            (task.id, receipt.id),
        )

        updated = open_items.change(
            database,
            item.id,
            item.revision,
            {"check_at": NOW + 7200},
            evidence="The signed webhook supplied no new venue.",
            task_id=task.id,
            now=NOW,
        )

        assert updated.check_at == NOW + 7200
        assert open_items.view(updated)["source_refs"] == []


@pytest.mark.parametrize("owner", ["user", "them", "atlas", "none"])
def test_an_item_says_whose_job_it_is(owner: str) -> None:
    with closing(connect()) as database:
        task = asked(database, "Handle the venue", now=NOW)
        item = open_items.add(
            database,
            {**GOAL, "waiting_on": owner, "check_at": NOW + 3600},
            evidence="The user said the venue cancelled.",
            task_id=task.id,
            now=NOW,
        )
        assert item.waiting_on == owner


def test_me_no_longer_names_an_owner_since_atlas_read_it_as_itself() -> None:
    with closing(connect()) as database:
        task = asked(database, "Handle the venue", now=NOW)
        with pytest.raises(ValueError) as refused:
            open_items.add(
                database,
                {**GOAL, "waiting_on": "me", "check_at": NOW + 3600},
                evidence="The user said the venue cancelled.",
                task_id=task.id,
                now=NOW,
            )
        assert "waiting_on is user, them, atlas or none" in str(refused.value)
