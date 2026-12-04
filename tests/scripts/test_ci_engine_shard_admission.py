"""The merge queue shares esoteria-ci with pull-request feedback."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_only_esoteria_merge_candidates_cap_parallel_engine_shards() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())
    strategy = workflow["jobs"]["python-tests"]["strategy"]

    assert strategy["max-parallel"] == (
        "${{ github.event_name == 'merge_group' && "
        "needs.changes.outputs.machine == 'atlas-ci' && 3 || 256 }}"
    )
    assert strategy["matrix"] == {
        "include": "${{ fromJSON(needs.changes.outputs.python-tests-shards) }}"
    }
    assert strategy["fail-fast"] is False
