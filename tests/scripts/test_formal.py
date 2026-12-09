"""scripts/formal.py holds the code a formal model describes to that model, and each model's
breaks to its current text."""

import json
from pathlib import Path

import pytest

from formal import (
    MODELS,
    breaks,
    broken,
    cfg_properties,
    check_covers,
    covered_source,
    digest,
    model_file,
    stale,
    theorem_at,
    with_only_property,
    without_properties,
)

DESK = """class Desk:
    def settle(self) -> int:
        return 1

    def other(self) -> int:
        return 2


def press() -> int:
    return 3
"""


def _repo(tmp_path: Path, text: str = DESK) -> Path:
    (tmp_path / "desk.py").write_text(text)
    return tmp_path


def test_a_covered_method_function_or_file_is_read_whole(tmp_path: Path) -> None:
    root = _repo(tmp_path)

    assert covered_source(root, "desk.py", "Desk.settle").startswith("def settle(self)")
    assert covered_source(root, "desk.py", "press") == "def press() -> int:\n    return 3"
    assert covered_source(root, "desk.py", "*") == DESK


CLIENT = """export class Client {
  private follow(id: string): void {
    if (id) {
      this.seen = 1;
    }
  }

  async replay(): Promise<void> {
    return;
  }
}
"""


def test_a_covered_typescript_method_is_read_to_its_closing_brace(tmp_path: Path) -> None:
    (tmp_path / "client.ts").write_text(CLIENT)

    follow = covered_source(tmp_path, "client.ts", "Client.follow")
    assert follow.startswith("  private follow(id: string)")
    assert follow.endswith("    }\n  }")
    assert covered_source(tmp_path, "client.ts", "Client.replay").startswith("  async replay()")
    with pytest.raises(LookupError):
        covered_source(tmp_path, "client.ts", "Client.missing")


def test_a_change_to_covered_code_is_stale_and_one_beside_it_is_not(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    covers = {"desk.py": {"Desk.settle": digest(covered_source(root, "desk.py", "Desk.settle"))}}

    _repo(tmp_path, DESK.replace("return 2", "return 20"))
    assert stale(root, covers) == []

    _repo(tmp_path, DESK.replace("return 1", "return 10"))
    assert stale(root, covers) == ["desk.py Desk.settle"]


def test_covered_code_that_moved_away_is_stale(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    covers = {"desk.py": {"Desk.settle": digest(covered_source(root, "desk.py", "Desk.settle"))}}

    _repo(tmp_path, DESK.replace("def settle", "def settled"))

    assert stale(root, covers) == ["desk.py Desk.settle"]


def test_a_break_whose_text_is_not_there_exactly_once_is_refused() -> None:
    with pytest.raises(ValueError, match="0 times"):
        broken("A == 1", [("B == 2", "B == 3")])
    with pytest.raises(ValueError, match="2 times"):
        broken("A == 1 /\\ A == 1", [("A == 1", "A == 2")])


LEAN = """def kept : Bool := true

/-- A doc line. -/
theorem first (h : kept = true) : True := by
  trivial

theorem second : True := by
  trivial

def after : Nat := 1
"""


def test_a_lean_error_is_placed_in_the_theorem_whose_proof_holds_it() -> None:
    assert theorem_at(LEAN, 5) == "first"
    assert theorem_at(LEAN, 8) == "second"
    assert theorem_at(LEAN, 1) == ""
    assert theorem_at(LEAN, 10) == ""


FOLDERS = sorted(
    {path.parent for pattern in ("*/*.tla", "*/*.lean") for path in MODELS.glob(pattern)}
)


@pytest.mark.parametrize("folder", FOLDERS, ids=[folder.name for folder in FOLDERS])
def test_every_models_breaks_apply_to_its_text(folder: Path) -> None:
    model = model_file(folder).read_text()
    for each in breaks(folder):
        assert broken(model, each.edits) != model, each.name
        assert each.fails in model, f"{each.name}: {each.fails} is no property of the model"


def test_parallel_check_reports_a_failure_after_running_every_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    import formal

    seen: list[str] = []
    for name in ("broken", "healthy"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "Model.tla").touch()
        (folder / "breaks.json").write_text("[]")

    def check(folder: Path, *, processors: int | None = None) -> bool:
        seen.append(folder.name)
        return folder.name == "healthy"

    monkeypatch.setattr(formal, "MODELS", tmp_path)
    monkeypatch.setattr(formal, "check_model", check)
    monkeypatch.setattr(formal, "install", lambda: None)
    monkeypatch.setattr(sys, "argv", ["formal.py", "check", "--jobs", "2"])

    assert formal.main() == 1
    assert sorted(seen) == ["broken", "healthy"]


def test_default_jobs_uses_all_available_cores_and_gives_models_all_processors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    import formal

    seen_processors: list[int | None] = []
    for name in ("first", "second"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "Model.tla").touch()
        (folder / "breaks.json").write_text("[]")

    def check(folder: Path, *, processors: int | None = None) -> bool:
        seen_processors.append(processors)
        return True

    def eight_cores(_pid: int) -> set[int]:
        return set(range(8))

    monkeypatch.setattr(formal, "MODELS", tmp_path)
    monkeypatch.setattr(formal, "check_model", check)
    monkeypatch.setattr(formal, "install", lambda: None)
    monkeypatch.setattr(formal.os, "sched_getaffinity", eight_cores, raising=False)
    monkeypatch.setattr(sys, "argv", ["formal.py", "check"])

    assert formal.main() == 0
    assert seen_processors == [8, 8]


def test_a_stale_model_names_its_own_skill(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    record = tmp_path / "formal" / "desk_press" / "covers.json"
    record.parent.mkdir(parents=True)
    covers = {"desk.py": {"Desk.settle": digest(covered_source(root, "desk.py", "Desk.settle"))}}
    record.write_text(json.dumps({"sync": "0" * 40, "skill": "formal-desk", "covers": covers}))
    _repo(tmp_path, DESK.replace("return 1", "return 10"))

    assert not check_covers(root, update=False)
    assert "/formal-desk" in capsys.readouterr().out


@pytest.mark.parametrize("record", sorted(Path("formal").glob("*/covers.json")), ids=str)
def test_every_model_names_a_skill_that_exists(record: Path) -> None:
    skill = json.loads(record.read_text()).get("skill")
    assert skill, f'{record}: add "skill": the .claude/skills folder that checks this model'
    assert Path(".claude/skills", skill, "SKILL.md").is_file(), f"{record}: no skill {skill}"


def test_cfg_properties_and_single_property_isolation() -> None:
    cfg = (
        "SPECIFICATION Spec\n"
        "INVARIANTS\n"
        "    TypeOK\n"
        "PROPERTIES\n"
        "    FirstLive\n"
        "    SecondLive \\* comment\n"
        "CHECK_DEADLOCK FALSE\n"
    )
    assert cfg_properties(cfg) == ["FirstLive", "SecondLive"]
    isolated = with_only_property(cfg, "SecondLive")
    assert cfg_properties(isolated) == ["SecondLive"]
    assert "TypeOK" in isolated
    assert "CHECK_DEADLOCK FALSE" in isolated
    safety_only = without_properties(cfg)
    assert cfg_properties(safety_only) == []
    assert "TypeOK" in safety_only
    assert "CHECK_DEADLOCK FALSE" in safety_only
