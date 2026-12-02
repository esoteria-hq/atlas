"""Every top-level module of the engine sits in a layer of the engine's layers contract in
`pyproject.toml`, so an import that points up a layer fails `lint-imports`; a module in no layer
fails here, naming the lowest layer it may sit in
(docs/adr/2026-11-08-every-engine-module-sits-in-an-import-layer.md)."""

import ast
import re
import tomllib
from dataclasses import dataclass

import pytest
from release import ROOT

ENGINE = ROOT / "atlas"
CONTRACT = "The engine's layers: each module imports only the layers below it"


@dataclass(frozen=True)
class Layer:
    modules: list[str]
    independent: bool
    """Siblings joined by "|" import none of each other; siblings joined by ":" may."""


def engine_modules() -> set[str]:
    files = {path.stem for path in ENGINE.glob("*.py") if path.stem != "__init__"}
    return files | {init.parent.name for init in ENGINE.glob("*/__init__.py")}


def layer_stack() -> list[Layer]:
    """The contract's layers, highest first."""
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    contract = next(
        found for found in config["tool"]["importlinter"]["contracts"] if found["name"] == CONTRACT
    )
    return [
        Layer([name.strip() for name in re.split(r"[|:]", layer)], independent=":" not in layer)
        for layer in contract["layers"]
    ]


def atlas_imports(module: str) -> set[str]:
    """The other top-level engine modules `atlas.<module>` imports anywhere in its code."""
    single = ENGINE / f"{module}.py"
    sources = [single] if single.exists() else sorted((ENGINE / module).rglob("*.py"))
    found: set[str] = set()
    for source in sources:
        for node in ast.walk(ast.parse(source.read_text())):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
                if node.module == "atlas":
                    names += [f"atlas.{alias.name}" for alias in node.names]
            else:
                continue
            found |= {name.split(".")[1] for name in names if name.startswith("atlas.")}
    return found - {module}


def where_it_goes(module: str, imports: set[str], stack: list[Layer]) -> str:
    """The fix for a module in no layer that imports `imports`: the lowest layer it may sit in."""
    position = {name: index for index, layer in enumerate(stack) for name in layer.modules}
    imported = sorted(imports & position.keys(), key=position.__getitem__)
    add = f'in pyproject.toml, add {module!r} to the layers of the contract "{CONTRACT}"'
    if imported and position[imported[0]] == 0:
        return (
            f"atlas.{module} is in no import layer, and it imports atlas.{imported[0]}, the "
            "entry point at the top: nothing imports the CLI. Fix: move what it needs out of "
            f"atlas.{imported[0]} into a lower module, then {add}."
        )
    if not imported:
        target = len(stack) - 1
        reason = "it imports nothing of Atlas, so it goes in the bottom layer"
    elif stack[position[imported[0]]].independent:
        target = position[imported[0]] - 1
        reason = f"it imports atlas.{imported[0]}, so it goes one layer above that one's"
    else:
        target = position[imported[0]]
        reason = (
            f"it imports atlas.{imported[0]}, so it goes beside it (siblings joined by "
            '":" may import each other)'
        )
    return (
        f"atlas.{module} is in no import layer. Fix: {add}: {reason}, the layer holding "
        f"{stack[target].modules[0]!r}. A new command goes with the commands and a new program "
        "with the programs (the comment on each layer says what it holds). If a module in a lower "
        'layer, or a "|" sibling, imports it, that importer must sit above it: give the new '
        "module a layer of its own between what it imports and its importer, or move the "
        "importer up."
    )


def test_every_engine_module_sits_in_a_layer() -> None:
    stack = layer_stack()
    layered = {name for layer in stack for name in layer.modules}

    unlayered = sorted(engine_modules() - layered)

    assert not unlayered, "\n\n".join(
        where_it_goes(module, atlas_imports(module), stack) for module in unlayered
    )


STACK = [
    Layer(["cli"], independent=True),
    Layer(["api", "builder"], independent=True),
    Layer(["harness"], independent=True),
    Layer(["integrations", "store"], independent=True),
    Layer(["config", "apps"], independent=False),
    Layer(["paths", "time_zones"], independent=False),
]


@pytest.mark.parametrize(
    ("imports", "layer"),
    [
        ({"store", "paths"}, "the layer holding 'harness'"),
        ({"apps", "paths"}, "the layer holding 'config'"),
        (set[str](), "the layer holding 'paths'"),
    ],
    ids=["above a | layer", "beside a : sibling", "imports nothing"],
)
def test_a_module_in_no_layer_is_told_the_lowest_layer_it_may_sit_in(
    imports: set[str], layer: str
) -> None:
    fix = where_it_goes("lead_scores", imports, STACK)

    assert "add 'lead_scores' to the layers" in fix
    assert layer in fix


def test_a_module_importing_the_cli_is_told_that_is_the_mistake() -> None:
    fix = where_it_goes("lead_scores", {"cli", "store"}, STACK)

    assert "nothing imports the CLI" in fix
    assert "the layer holding" not in fix
