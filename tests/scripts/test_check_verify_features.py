from pathlib import Path

from check_verify_features import DRIVER_FILE, FEATURES_DIR, FIXTURE_FILE, problems


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _scaffold(root: Path) -> None:
    _write(
        root,
        DRIVER_FILE,
        'switch (command) {\n  case "up":\n  case "click":\n  case "down":\n    break;\n}\n',
    )
    _write(
        root,
        FIXTURE_FILE,
        'export const FIXTURES = {\n  productivity: "productivity-engine.py",\n'
        '  "own-key": "k.py",\n};\n',
    )
    _write(root, f"{FEATURES_DIR}/README.md", "| [Demo](./demo.md) | demo |\n")
    _write(root, "atlas/demo.py", "X = 1\n")


def test_clean_feature_map_passes(tmp_path: Path) -> None:
    _scaffold(tmp_path)
    _write(
        tmp_path,
        f"{FEATURES_DIR}/demo.md",
        "# Demo\n\nRun `$V up --fixture productivity`, `$V exec ls`, and check `atlas/demo.py`.\n"
        "See [README](./README.md).\n",
    )
    assert problems(tmp_path) == []


def test_broken_links_unknown_commands_fixtures_and_missing_index_are_flagged(
    tmp_path: Path,
) -> None:
    _scaffold(tmp_path)
    _write(
        tmp_path,
        f"{FEATURES_DIR}/demo.md",
        "# Demo\n\nRun `$V bogus --fixture missing` and see [Gone](./gone.md) and "
        "`atlas/nope.py`.\n",
    )
    _write(tmp_path, f"{FEATURES_DIR}/unlisted.md", "# Unlisted\n")

    found = problems(tmp_path)
    assert any("unknown verify-atlas command `bogus`" in item for item in found)
    assert any("unknown --fixture `missing`" in item for item in found)
    assert any("broken link `./gone.md`" in item for item in found)
    assert any("`atlas/nope.py` does not exist" in item for item in found)
    assert any("unlisted.md:1: not listed" in item for item in found)
