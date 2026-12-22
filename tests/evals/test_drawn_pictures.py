"""The drawn-pictures eval's counting: a win needs both orders, and a split is weighed."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

HERE = Path(__file__).parents[2] / "evals" / "drawn-pictures"


@pytest.fixture
def judge(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.setattr(sys, "path", [str(HERE), *sys.path])
    specification = importlib.util.spec_from_file_location("drawn_judge", HERE / "judge.py")
    assert specification is not None and specification.loader is not None
    loaded = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(loaded)
    for name in ("claude_cli", "draw"):
        monkeypatch.delitem(sys.modules, name)
    return loaded


def test_a_win_needs_both_orders_to_agree(judge: ModuleType) -> None:
    assert judge.settled([("after", 2, ""), ("after", 1, "")]) == "after"
    assert judge.settled([("after", 2, ""), ("before", 1, "")]) == "tie"
    assert judge.settled([("tie", 1, ""), ("tie", 1, "")]) == "tie"


@pytest.mark.parametrize(
    ("wins", "losses", "likely"), [(11, 0, 0.001), (6, 4, 0.754), (0, 0, 1.0), (1, 1, 1.0)]
)
def test_the_sign_test_weighs_a_split(
    judge: ModuleType, wins: int, losses: int, likely: float
) -> None:
    assert round(judge.sign_test(wins, losses), 3) == likely
