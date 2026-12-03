"""The travel, home, money, health and media skills (ticket 13 in .scratch/skills-upgrade/issues/):
in a real run `flight-tracking` loads by name with its monitoring on Atlas's routines and Open
items, and a step Atlas lacks reaches the model marked."""

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI
from tests.outside_words import words


def test_flight_tracking_loads_by_name_with_monitoring_on_routines(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    told = run_tool(fake_openai, rpc, "Skill", {"name": "flight-tracking"}).result["content"]

    assert "A missing signal or a delayed feed establishes neither a cancellation" in told
    assert (
        'Search with `UpdateOpenItems` and `UpdateRoutine` with action "get", use a matching'
        " Open item" in told
    )
    assert 'otherwise create one with `UpdateRoutine` with action "create"' in told
    assert "FlightAware (missing) for live status" in told
    assert "Gmail (the `using-google` skill)" in told
    assert "runtime hands off" not in told
    for absent in words("life_skills"):
        assert absent not in told
    assert "/opt/" not in told


def test_a_place_discovery_step_atlas_lacks_reaches_the_model_marked(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    told = run_tool(fake_openai, rpc, "Skill", {"name": "place-discovery"}).result["content"]

    marked = "Atlas can't do this step yet: maps and routing\n- Search for candidates with a place"
    assert marked in told
