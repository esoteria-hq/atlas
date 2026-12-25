"""Discovery tools whose runner is withheld never appear in a Subagent manifest, and provider
method search only points at its runner when that runner is offered in the run."""

import pytest

from atlas.tools.call_refusals import subagent_manifest
from atlas.tools.registry import (
    BACKGROUND_TYPES,
    SUBAGENT_TYPES,
    registered_names,
)

DISCOVERY_RUNNER_PAIRS: tuple[tuple[str, str], ...] = (
    ("SearchGoogleMethods", "RunGoogleMethod"),
    ("SearchMicrosoftMethods", "RunMicrosoftMethod"),
    ("SearchAppActions", "RunAppAction"),
    ("SearchInstantlyMethods", "RunInstantlyMethod"),
)


@pytest.mark.parametrize("subagent_type", [*SUBAGENT_TYPES, *BACKGROUND_TYPES])
@pytest.mark.parametrize("readonly", [False, True])
def test_no_manifest_offers_discovery_tool_without_its_runner(
    subagent_type: str, readonly: bool
) -> None:
    manifest = subagent_manifest(
        subagent_type,  # pyright: ignore[reportArgumentType] - parametrized over Literal values
        readonly=readonly,
    )

    orphaned = [
        (search, runner)
        for search, runner in DISCOVERY_RUNNER_PAIRS
        if search in manifest.gives and runner not in manifest.gives
    ]
    assert orphaned == [], f"{subagent_type} (readonly={readonly}) grants orphaned {orphaned}"

    placed = [
        tool for group in (manifest.gives, *(w.tools for w in manifest.withheld)) for tool in group
    ]
    assert sorted(placed) == sorted(registered_names())


@pytest.mark.parametrize("readonly", [False, True])
def test_proactive_researcher_withholds_all_discovery_and_runner_pairs(readonly: bool) -> None:
    manifest = subagent_manifest("proactiveResearcher", readonly=readonly)

    for search, runner in DISCOVERY_RUNNER_PAIRS:
        assert search not in manifest.gives
        assert runner not in manifest.gives
        assert manifest.reason(search)
        assert manifest.reason(runner)


@pytest.mark.parametrize("subagent_type", ["executor", "knowledgeWork"])
def test_writable_work_subagents_keep_work_discovery_and_runner_pairs(
    subagent_type: str,
) -> None:
    manifest = subagent_manifest(
        subagent_type,  # pyright: ignore[reportArgumentType] - parametrized over Literal values
        readonly=False,
    )

    for search, runner in (
        ("SearchGoogleMethods", "RunGoogleMethod"),
        ("SearchMicrosoftMethods", "RunMicrosoftMethod"),
        ("SearchAppActions", "RunAppAction"),
    ):
        assert search in manifest.gives
        assert runner in manifest.gives


@pytest.mark.parametrize("subagent_type", ["executor", "knowledgeWork", "clone"])
def test_readonly_work_subagents_withhold_discovery_and_runner_pairs(
    subagent_type: str,
) -> None:
    manifest = subagent_manifest(
        subagent_type,  # pyright: ignore[reportArgumentType] - parametrized over Literal values
        readonly=True,
    )

    for search, runner in DISCOVERY_RUNNER_PAIRS:
        assert search not in manifest.gives
        assert runner not in manifest.gives
        assert manifest.reason(search)
