from pathlib import Path

from check_dead_code import unimported_modules, unused_added_definitions


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_unimported_module_under_atlas_is_flagged(tmp_path: Path) -> None:
    _write(tmp_path, "atlas/used.py", "VALUE = 1\n")
    _write(tmp_path, "atlas/orphan.py", "VALUE = 2\n")
    _write(tmp_path, "atlas/cli.py", "from atlas.used import VALUE\n")
    _write(tmp_path, "pyproject.toml", '[project.scripts]\natlas = "atlas.cli:main"\n')

    assert unimported_modules(tmp_path) == [
        "atlas/orphan.py:1: module `atlas.orphan` is not imported anywhere: wire it in or delete it"
    ]


def test_relative_imports_and_dynamic_tools_pass_unimported_check(tmp_path: Path) -> None:
    _write(tmp_path, "atlas/pkg/__init__.py", "from .helper import run\n")
    _write(tmp_path, "atlas/pkg/helper.py", "def run() -> int:\n    return 1\n")
    _write(tmp_path, "atlas/tools/some_tool.py", "def handle() -> None:\n    pass\n")

    assert unimported_modules(tmp_path) == []


def test_unused_added_public_definition_is_flagged_while_private_and_used_pass(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "atlas/feature.py",
        "def _local_helper() -> int:\n    return 1\n\n"
        "def used_fn() -> int:\n    return _local_helper()\n\n"
        "def dead_fn() -> int:\n    return 2\n",
    )
    _write(tmp_path, "tests/test_feature.py", "from atlas.feature import used_fn\n")

    found = unused_added_definitions(tmp_path, lambda _: "", {"atlas/feature.py"})
    assert len(found) == 1
    assert "atlas/feature.py:7: `dead_fn`" in found[0]


def test_existing_definitions_and_decorated_or_all_exported_definitions_are_not_flagged(
    tmp_path: Path,
) -> None:
    old = "def pre_existing() -> int:\n    return 1\n"
    new = (
        old + '\n__all__ = ["listed_fn"]\n\n'
        "def listed_fn() -> int:\n    return 2\n\n"
        "@register\n"
        "def hooked_fn() -> int:\n    return 3\n"
    )
    _write(tmp_path, "atlas/feature.py", new)

    assert unused_added_definitions(tmp_path, lambda _: old, {"atlas/feature.py"}) == []
