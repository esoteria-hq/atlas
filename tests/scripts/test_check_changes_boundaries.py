"""check_changes fails a change that moves an enforced boundary (what an existing engine module may
import, a file ruff exempts, a task started with no owner) unless it adds an ADR or names one on
a line it adds there; a new module taking its place, and a boundary drawn tighter, pass."""

import textwrap
from pathlib import Path

from check_changes import problems

from tests.scripts.test_check_changes import repo_on_main, write

ADR = "docs/adr/2026-11-08-every-engine-module-sits-in-an-import-layer.md"
NEW_ADR = "docs/adr/2026-12-05-the-store-may-read-the-tools.md"
PYPROJECT = textwrap.dedent(
    '''\
    [tool.ruff.lint.per-file-ignores]
    "atlas/clock.py" = ["TID251"]

    [tool.importlinter]
    root_package = "atlas"

    [[tool.importlinter.contracts]]
    name = "The engine's layers"
    type = "layers"
    containers = ["atlas"]
    layers = [
        "api",
        "tools | harness",
        """store : config""",
        "paths",
    ]

    [[tool.importlinter.contracts]]
    name = "The store imports nothing above it"
    type = "forbidden"
    source_modules = ["atlas.store"]
    forbidden_modules = ["atlas.tools", "atlas.harness"]
    broken_contract_guidance = "Fix: move it down."
    '''
)
TASKS = textwrap.dedent(
    """\
    EXCEPTIONS: dict[tuple[str, str], tuple[int, str]] = {
        ("atlas/tools/a.py", "_wait"): (2, "awaited"),
    }
    """
)
BASE = {
    "pyproject.toml": PYPROJECT,
    "scripts/check_background_tasks.py": TASKS,
    ADR: "# Every engine module sits in an import layer\n",
}
FIX = (
    "moves an enforced boundary: name the ADR that covers each on a line this change adds within "
    "it, or add a docs/adr/ file that names it"
)


def changed(tmp_path: Path, old: str, new: str, file: str = "pyproject.toml") -> list[str] | None:
    repo_on_main(tmp_path, BASE)
    text = BASE[file]
    assert old in text
    write(tmp_path, file, text.replace(old, new))
    return problems(tmp_path)


def test_moving_a_module_to_another_layer_fails(tmp_path: Path) -> None:
    assert changed(
        tmp_path, '"tools | harness",\n    """store', '"tools",\n    """harness : store'
    ) == [f"pyproject.toml:1: the engine's import contracts (The engine's layers) {FIX}"]


def test_letting_independent_siblings_import_each_other_fails(tmp_path: Path) -> None:
    assert changed(tmp_path, '"tools | harness"', '"tools : harness"') == [
        f"pyproject.toml:1: the engine's import contracts (The engine's layers) {FIX}"
    ]


def test_dropping_a_forbidden_module_fails(tmp_path: Path) -> None:
    assert changed(tmp_path, '["atlas.tools", "atlas.harness"]', '["atlas.harness"]') == [
        f"pyproject.toml:1: the engine's import contracts (The store imports nothing above it) "
        f"{FIX}"
    ]


def test_ignoring_an_import_fails(tmp_path: Path) -> None:
    ignored = (
        'forbidden_modules = ["atlas.tools", "atlas.harness"]\n'
        'ignore_imports = ["atlas.store.a -> atlas.tools.b"]'
    )
    assert changed(tmp_path, 'forbidden_modules = ["atlas.tools", "atlas.harness"]', ignored) == [
        f"pyproject.toml:1: the engine's import contracts (The store imports nothing above it) "
        f"{FIX}"
    ]


def test_deleting_a_contract_fails(tmp_path: Path) -> None:
    contract = PYPROJECT[PYPROJECT.index('\n[[tool.importlinter.contracts]]\nname = "The store') :]
    assert changed(tmp_path, contract, "\n") == [
        f"pyproject.toml:1: the engine's import contracts (The store imports nothing above it) "
        f"{FIX}"
    ]


def test_renaming_a_contract_passes(tmp_path: Path) -> None:
    renamed = changed(tmp_path, "The store imports nothing above it", "The store reads no tools")
    assert renamed == []


def test_a_new_contract_on_existing_modules_passes(tmp_path: Path) -> None:
    contract = (
        '\n[[tool.importlinter.contracts]]\nname = "Tools reach no harness"\ntype = "forbidden"\n'
        'source_modules = ["atlas.tools"]\nforbidden_modules = ["atlas.harness"]\n'
    )
    assert changed(tmp_path, PYPROJECT, PYPROJECT + contract) == []


def test_exempting_a_file_from_a_ruff_rule_fails(tmp_path: Path) -> None:
    exempt = '"atlas/clock.py" = ["TID251"]\n"atlas/store/a.py" = ["TID251"]'
    assert changed(tmp_path, '"atlas/clock.py" = ["TID251"]', exempt) == [
        f"pyproject.toml:1: ruff's per-file-ignores (atlas/store/a.py) {FIX}"
    ]


def test_another_task_with_no_owner_fails(tmp_path: Path) -> None:
    more = '("atlas/tools/a.py", "_wait"): (2, "awaited"),\n    ("atlas/api/b.py", "go"): (1, "x"),'
    found = changed(
        tmp_path,
        '("atlas/tools/a.py", "_wait"): (2, "awaited"),',
        more,
        "scripts/check_background_tasks.py",
    )
    assert found == [
        "scripts/check_background_tasks.py:1: the tasks started with no owner in EXCEPTIONS "
        f"(atlas/api/b.py) {FIX}"
    ]


def test_a_move_naming_an_adr_on_an_added_line_passes(tmp_path: Path) -> None:
    named = f'"tools : harness",  # {ADR}'
    assert changed(tmp_path, '"tools | harness",', named) == []


def test_a_move_adding_an_adr_passes(tmp_path: Path) -> None:
    repo_on_main(tmp_path, BASE)
    write(tmp_path, "pyproject.toml", PYPROJECT.replace('"tools | harness"', '"tools : harness"'))
    write(tmp_path, NEW_ADR, "# The store may read the tools\n\nThe engine's layers now let...\n")
    assert problems(tmp_path) == []


def test_a_move_naming_an_adr_that_isnt_there_fails(tmp_path: Path) -> None:
    named = '"tools : harness",  # docs/adr/2026-12-05-made-up.md'
    assert changed(tmp_path, '"tools | harness",', named) == [
        f"pyproject.toml:1: the engine's import contracts (The engine's layers) {FIX}"
    ]


def test_a_new_module_taking_its_place_passes(tmp_path: Path) -> None:
    placed = changed(tmp_path, '"tools | harness",', '"tools | harness | voice",')
    assert placed == []


def test_a_new_modules_own_contract_and_forbidding_it_pass(tmp_path: Path) -> None:
    contract = (
        '\n[[tool.importlinter.contracts]]\nname = "Voice is a leaf"\ntype = "forbidden"\n'
        'source_modules = ["atlas.voice"]\nforbidden_modules = ["atlas.tools"]\n'
    )
    new = PYPROJECT.replace('"paths",', '"paths",\n    "voice",').replace(
        '["atlas.tools", "atlas.harness"]', '["atlas.tools", "atlas.harness", "atlas.voice"]'
    )
    assert changed(tmp_path, PYPROJECT, new + contract) == []


def test_drawing_a_boundary_tighter_passes(tmp_path: Path) -> None:
    assert changed(tmp_path, '"atlas/clock.py" = ["TID251"]\n', "") == []
    write(tmp_path, "pyproject.toml", PYPROJECT.replace('"""store : config"""', '"store | config"'))
    write(
        tmp_path,
        "scripts/check_background_tasks.py",
        TASKS.replace('(2, "awaited")', '(1, "awaited")'),
    )
    assert problems(tmp_path) == []


def test_rewording_a_contract_passes(tmp_path: Path) -> None:
    reworded = changed(tmp_path, '"Fix: move it down."', '"Fix: move the code down a layer."')
    assert reworded == []


def test_an_adr_named_in_one_loosened_contract_leaves_the_next_failing(tmp_path: Path) -> None:
    new = PYPROJECT.replace('"tools | harness",', f'"tools : harness",  # {ADR}').replace(
        '["atlas.tools", "atlas.harness"]', '["atlas.harness"]'
    )
    assert changed(tmp_path, PYPROJECT, new) == [
        f"pyproject.toml:1: the engine's import contracts (The store imports nothing above it) "
        f"{FIX}"
    ]


def test_an_adr_named_in_another_contracts_guidance_excuses_nothing(tmp_path: Path) -> None:
    new = PYPROJECT.replace('"tools | harness"', '"tools : harness"').replace(
        '"Fix: move it down."', f'"Fix: move it down ({ADR})."'
    )
    assert changed(tmp_path, PYPROJECT, new) == [
        f"pyproject.toml:1: the engine's import contracts (The engine's layers) {FIX}"
    ]


def test_an_adr_named_in_the_comment_above_a_contract_covers_it(tmp_path: Path) -> None:
    new = PYPROJECT.replace('"tools | harness"', '"tools : harness"').replace(
        '[[tool.importlinter.contracts]]\nname = "The engine',
        f'# {ADR}\n[[tool.importlinter.contracts]]\nname = "The engine',
    )
    assert changed(tmp_path, PYPROJECT, new) == []


def test_an_adr_named_on_one_exempted_file_leaves_the_next_failing(tmp_path: Path) -> None:
    exempt = (
        f'"atlas/clock.py" = ["TID251"]\n"atlas/store/a.py" = ["TID251"]  # {ADR}\n'
        '"atlas/store/b.py" = ["TID251"]'
    )
    assert changed(tmp_path, '"atlas/clock.py" = ["TID251"]', exempt) == [
        f"pyproject.toml:1: ruff's per-file-ignores (atlas/store/b.py) {FIX}"
    ]


def test_an_adr_named_in_a_contract_excuses_no_ruff_exemption(tmp_path: Path) -> None:
    new = PYPROJECT.replace(
        '"atlas/clock.py" = ["TID251"]',
        '"atlas/clock.py" = ["TID251"]\n"atlas/store/a.py" = ["TID251"]',
    ).replace('"Fix: move it down."', f'"Fix: move it down ({ADR})."')
    assert changed(tmp_path, PYPROJECT, new) == [
        f"pyproject.toml:1: ruff's per-file-ignores (atlas/store/a.py) {FIX}"
    ]


def test_an_adr_named_on_one_task_exception_leaves_the_next_failing(tmp_path: Path) -> None:
    more = (
        '("atlas/tools/a.py", "_wait"): (2, "awaited"),\n'
        f'    ("atlas/api/b.py", "go"): (1, "x"),  # {ADR}\n'
        '    ("atlas/api/c.py", "go"): (1, "x"),'
    )
    found = changed(
        tmp_path,
        '("atlas/tools/a.py", "_wait"): (2, "awaited"),',
        more,
        "scripts/check_background_tasks.py",
    )
    assert found == [
        "scripts/check_background_tasks.py:1: the tasks started with no owner in EXCEPTIONS "
        f"(atlas/api/c.py) {FIX}"
    ]


def test_a_new_adr_that_doesnt_name_the_contract_excuses_nothing(tmp_path: Path) -> None:
    repo_on_main(tmp_path, BASE)
    write(tmp_path, "pyproject.toml", PYPROJECT.replace('"tools | harness"', '"tools : harness"'))
    write(tmp_path, NEW_ADR, "# The store may read the tools\n")
    assert problems(tmp_path) == [
        f"pyproject.toml:1: the engine's import contracts (The engine's layers) {FIX}"
    ]
