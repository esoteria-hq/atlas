"""The harness imports every module statically: import-linter's contracts (`pyproject.toml`), that
the harness reaches tools and skills only through `atlas.tools.registry` and knows nothing of the
API, triggers or external services, see only static imports, so a dynamic one would pass them
unseen."""

import ast
from pathlib import Path

import atlas

HARNESS = Path(atlas.__file__).parent / "harness"
# Calls that import a module by a name only known as the code runs.
DYNAMIC = frozenset({"importlib.import_module", "import_module", "__import__"})


def _called(node: ast.Call) -> str:
    try:
        return ast.unparse(node.func)
    except ValueError:
        return ""


def test_the_harness_has_no_dynamic_import() -> None:
    found = sorted(
        f"{path.relative_to(HARNESS.parent.parent)}:{node.lineno}"
        for path in HARNESS.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Call) and _called(node) in DYNAMIC
    )
    assert found == [], (
        f"{found} import a module dynamically, which import-linter can't see: import it "
        "statically, and anything of atlas.tools or atlas.skills from atlas.tools.registry."
    )
