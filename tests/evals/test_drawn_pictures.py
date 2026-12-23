"""The drawn-pictures eval's own rules: what a case is asked and marked on, how marks and verdicts
are counted, and that a picture the harness lost is never a picture Atlas drew badly."""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from PIL import Image

HERE = Path(__file__).parents[2] / "evals" / "drawn-pictures"
RUN: dict[str, Any] = {
    "error": None,
    "tracePath": "/tmp/one/out/trace.jsonl",
    "durationSeconds": 300,
    "costUsd": 1.5,
    "judgeCostUsd": 1.0,
}


def _loaded(name: str, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.setattr(sys, "path", [str(HERE), *sys.path])
    specification = importlib.util.spec_from_file_location(f"drawn_{name}", HERE / f"{name}.py")
    assert specification is not None and specification.loader is not None
    loaded = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(loaded)
    for each in ("claude_cli", "eyes", "judge", "qualities", "suite"):
        monkeypatch.delitem(sys.modules, each, raising=False)
    return loaded


@pytest.fixture
def judge(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return _loaded("judge", monkeypatch)


@pytest.fixture
def keep(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return _loaded("keep", monkeypatch)


@pytest.fixture
def eyes(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return _loaded("eyes", monkeypatch)


@pytest.fixture
def open_model(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return _loaded("open_model", monkeypatch)


@pytest.fixture
def suite(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return _loaded("suite", monkeypatch)


def _case(marks: dict[str, bool], explanation: str = "judge votes: PASS") -> dict[str, Any]:
    graders = [
        {"name": name, "passed": passed, "judgeVotes": [passed] * 3, "explanation": explanation}
        for name, passed in marks.items()
    ]
    return {"cases": [{"name": "raccoon", "arms": {"with": [{**RUN, "graders": graders}]}}]}


def test_nobody_wins_on_a_share_two_orders_could_differ_by(judge: ModuleType) -> None:
    shares = (0.8, 0.54, 0.5, 0.46, 0.2)
    assert [judge.winner(share) for share in shares] == ["before", "tie", "tie", "tie", "after"]


def test_the_place_a_picture_was_shown_in_decides_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A judge who always likes the first more, and can't tell the two apart, ends up level."""
    eyes = _loaded("eyes", monkeypatch)
    said: dict[str, Any] = {name: {"a": "", "b": "", "scores": [7, 5]} for name in eyes.LOOKS}
    said["life"]["scores"] = [None, None]
    shown: list[int] = []

    def answer(model: str, system: str, parts: list[str | Path], *, side: int) -> str:
        shown.append(sum(isinstance(part, Path) for part in parts))
        return "Here: " + json.dumps(said | {"of_100": 70, "why": "brighter"})

    monkeypatch.setattr(eyes, "ask", answer)
    for name in ("one", "other"):
        folder = tmp_path / name / "0"
        folder.mkdir(parents=True)
        Image.new("RGB", (64, 48), "red").save(folder / "picture.png")
    found = eyes.looks("a-model", *sorted(tmp_path.glob("*/0/picture.png")))
    assert (found["share"], found["scores"]["detail"], found["scores"]["life"]) == (
        0.5,
        [6, 6],
        None,
    )
    assert shown == [10, 10]  # each picture whole and its four quarters


def test_a_judge_that_always_keeps_the_first_picture_shown_keeps_neither(
    keep: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def first(*_: object, **__: object) -> str:
        return '{"why": "it came first", "a": 90}'

    monkeypatch.setattr(keep, "ask", first)
    share, why = keep.second_kept("a judge", "a cup", tmp_path / "1.png", tmp_path / "2.png")
    assert (share, why) == (0.5, "it came first")


@pytest.mark.parametrize(
    ("shares", "kept"),
    [((0.9, 0.6, 0.1), True), ((0.9, 0.5, 0.1), False), ((0.5, 0.5, 0.5), False)],
)
def test_most_judges_must_keep_the_new_picture(
    keep: ModuleType, shares: tuple[float, ...], kept: bool
) -> None:
    assert keep.kept(dict(zip("abc", shares, strict=True))) is kept


def test_no_request_people_voted_on_is_in_both_halves(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    people = _loaded("people", monkeypatch)
    monkeypatch.setattr(people, "_PAIRS", tmp_path)
    for number in range(24):
        folder = tmp_path / f"code-{number:03d}"
        folder.mkdir()
        votes = {"request": f"a cat, number {number % 12}", "share": 0.9}
        (folder / "votes.json").write_text(json.dumps(votes))
    tune, exam = ({v["request"] for v in people.half(h).values()} for h in ("tune", "exam"))
    assert tune and exam and not tune & exam


@pytest.mark.parametrize(
    ("wins", "losses", "likely"), [(11, 0, 0.001), (6, 4, 0.754), (0, 0, 1.0), (1, 1, 1.0)]
)
def test_the_sign_test_weighs_a_split(
    judge: ModuleType, wins: int, losses: int, likely: float
) -> None:
    assert round(judge.sign_test(wins, losses), 3) == likely


def test_every_case_can_be_asked_and_marked(suite: ModuleType) -> None:
    every = suite.cases("every")
    assert {case["set"] for case in every.values()} == {"train", "test"}
    assert not set(suite.cases("train")) & set(suite.cases("test"))
    for case in every.values():
        assert tuple(suite.graders(case)) == suite.MARKS
        assert case["shows"] and case["watch"]
        assert all(word in suite.graders(case)["words"] for word in case.get("words", []))


def test_the_plugin_is_a_copy_the_skill_can_change_under(
    suite: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(suite, "RUNS", tmp_path / "runs")
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text("first")
    chosen = suite.cases("raccoon,quote-card")
    root = suite.plugin("one", skill, chosen, "claude-opus-5-6")
    (skill / "SKILL.md").write_text("changed while it ran")
    assert (root / "skills/drawing-pictures/SKILL.md").read_text() == "first"
    asks = json.loads((root / "asks.json").read_text())
    prompt = (root / "evals/quote-card/prompt.md").read_text()
    assert prompt.endswith(f"\n---\n{asks['quote-card']}\n")
    assert {each.stem for each in (root / "evals/raccoon/graders").iterdir()} == set(suite.MARKS)


def test_marks_are_counted_and_the_judges_cost_kept_apart(suite: ModuleType) -> None:
    marks = dict.fromkeys(suite.MARKS, True) | {"sound": False}
    told = suite.told(suite.rows([_case(marks)]))
    assert (told["pictures"], told["broke"]) == (1, 0)
    assert (told["score"], told["all_five"], told["marks"]["sound"]) == (0.8, 0.0, 0.0)
    assert (told["median_usd"], told["judge_usd"]) == (0.5, 1.0)


def test_a_picture_the_harness_lost_is_not_a_bad_picture(suite: ModuleType) -> None:
    lost = _case(dict.fromkeys(suite.MARKS, False), 'path "picture.png" does not exist')
    told = suite.told(suite.rows([lost]))
    assert (told["pictures"], told["broke"], told["score"]) == (0, 1, 0.0)


def test_a_judge_is_told_a_shape_only_when_one_was_asked_for(suite: ModuleType) -> None:
    any_shape = {**suite.cases("every")["raccoon"], "shape": "1:1"}
    assert "Aspect ratio" not in suite._asked(any_shape)
    assert "no shape was asked for" in suite.graders(any_shape)["asked"]
    poster = {**any_shape, "shape": "3:4"}
    assert "Aspect ratio 3:4" in suite._asked(poster)
    assert "(shape 3:4)" in suite.graders(poster)["asked"]


def test_an_open_model_is_asked_for_every_shape_a_brief_names(open_model: ModuleType) -> None:
    briefs = json.loads((HERE / "cases.json").read_text())
    assert {case["shape"] for case in briefs.values()} <= set(open_model.SIZES)
    for width, height in open_model.SIZES.values():
        assert width % 16 == height % 16 == 0


def test_an_open_model_gets_the_words_and_its_own_files_and_steps(open_model: ModuleType) -> None:
    out = Path("picture.png")
    asked = open_model.command("klein", "a red fox; in snow", "16:9", Path("weights"), out)
    assert asked[asked.index("--prompt") + 1] == "a red fox; in snow"
    assert asked[asked.index("--steps") + 1] == "4"
    assert asked[asked.index("--diffusion-model") + 1] == "weights/flux-2-klein-4b-Q4_0.gguf"
    assert open_model.FILES.keys() == open_model.STEPS.keys()


def test_a_quality_the_judge_leaves_out_either_way_is_no_score(
    eyes: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    left_out = {"type": {"scores": None}, "idea": {"scores": [None, None]}}
    given = {"type": {"scores": [5, 6]}, "idea": {"scores": [7, 7]}}
    answers = iter(
        [left_out | {"truth": {"scores": [8, 4]}}, given | {"truth": {"scores": [2, 6]}}]
    )

    def answer(*_: object) -> object:
        return next(answers)

    monkeypatch.setattr(eyes, "_asked", answer)
    found = eyes._both("judge", "", "", Path("a"), Path("b"), ("type", "idea", "truth"))
    assert found["scores"] == {"type": None, "idea": None, "truth": [7, 3]}
