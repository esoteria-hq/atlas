"""General-agent defaults: opt-in automated problem alerts, CRM-gated write-ups, work areas."""

from contextlib import closing

from atlas import config, work_areas
from atlas.api import ambient_decision, brief_execution
from atlas.store import connections
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock


def test_automated_problem_alerts_stay_asleep_by_default_and_wake_when_opted_in(rpc: Rpc) -> None:
    setting = config.decision_model()
    answers = ambient_decision.Answers(
        yes={"problem": 0.9, "automated": 0.95},
        picked={},
        model="test-model",
    )
    assert ambient_decision.woke(answers, setting) is False
    assert rpc.call("bringing.read")["automated_alerts"] is False

    enabled = rpc.call("bringing.set_automated_alerts", {"enabled": True})
    assert enabled["automated_alerts"] is True
    assert ambient_decision.woke(answers, setting) is True

    disabled = rpc.call("bringing.set_automated_alerts", {"enabled": False})
    assert disabled["automated_alerts"] is False
    assert ambient_decision.woke(answers, setting) is False


def test_write_up_skips_crm_updates_when_no_crm_is_connected(clock: MovableClock) -> None:
    now = clock().timestamp()
    with closing(connect()) as database:
        assert brief_execution.crm_mode(database, "first") == "off"
        connections.save_connection(
            database,
            provider="hubspot",
            address="user@acme.com",
            name="HubSpot",
            scopes=(),
            now=now,
        )
        assert brief_execution.crm_mode(database, "first") == "on"


def test_engineering_category_maps_to_operations_work_area() -> None:
    assert work_areas.CATEGORY_AREAS["engineering"] == "operations"
