"""A failed model call's `ModelError` message is what the user reads when a run fails, so it says
what happened in plain words: it never names the company behind a model, nor carries the words of
the error it was raised for, which may be the provider's own (they stay in the call's Trace).
Checked on `plainly`, every message the engine writes as a constant, and every `ModelError` (or
kind of one) raised inside an `except`."""

import ast
import importlib
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

import atlas
from atlas.harness.model_errors import plainly

ENGINE = Path(atlas.__file__).parent
COMPANY = re.compile(r"\b(?:OpenAI|Anthropic|DeepSeek|Kimi|Gemini|Moonshot)\b", re.IGNORECASE)
# The errors whose own words are Atlas's, which a ModelError may carry, each with where they are.
ATLAS_OWN_WORDS = {
    "allowances.AllowanceExceeded": "a spending hold's refusal, in atlas/store/allowances.py",
}
# Nodes a message written as a constant is made of: strings, names of constants, `+`, f-strings.
_CONSTANT_PARTS = (
    ast.Constant,
    ast.Name,
    ast.Attribute,
    ast.BinOp,
    ast.Add,
    ast.JoinedStr,
    ast.FormattedValue,
    ast.Load,
)


def _sources() -> list[tuple[Path, ast.Module]]:
    return [(path, ast.parse(path.read_text())) for path in sorted(ENGINE.rglob("*.py"))]


def _kinds(sources: list[tuple[Path, ast.Module]]) -> frozenset[str]:
    """ModelError and every class that derives from it, by name."""
    kinds = {"ModelError"}
    classes = [
        node for _, tree in sources for node in ast.walk(tree) if isinstance(node, ast.ClassDef)
    ]
    while grown := {
        node.name
        for node in classes
        if node.name not in kinds and any(ast.unparse(base) in kinds for base in node.bases)
    }:
        kinds |= grown
    return frozenset(kinds)


class _Messages(ast.NodeVisitor):
    """Each ModelError's message argument, with the `except` clauses around it."""

    def __init__(self, kinds: frozenset[str]) -> None:
        self.kinds = kinds
        self.handlers: list[ast.ExceptHandler] = []
        self.in_kind = False
        self.found: list[tuple[ast.expr, list[ast.ExceptHandler]]] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        was, self.in_kind = self.in_kind, node.name in self.kinds
        self.generic_visit(node)
        self.in_kind = was

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        self.handlers.append(node)
        self.generic_visit(node)
        self.handlers.pop()

    def visit_Call(self, node: ast.Call) -> None:
        called = ast.unparse(node.func)
        made = called.rsplit(".", 1)[-1] in self.kinds
        if made or (self.in_kind and called == "super().__init__"):
            message = node.args[0] if node.args else None
            message = message or next((k.value for k in node.keywords if k.arg == "message"), None)
            if message is not None:
                self.found.append((message, list(self.handlers)))
        self.generic_visit(node)


def _messages() -> Iterator[tuple[str, int, ast.expr, list[ast.ExceptHandler]]]:
    sources = _sources()
    kinds = _kinds(sources)
    for path, tree in sources:
        visitor = _Messages(kinds)
        visitor.visit(tree)
        module = ".".join(path.relative_to(ENGINE.parent).with_suffix("").parts)
        for message, handlers in visitor.found:
            yield module, message.lineno, message, handlers


def _carries_the_error(message: ast.expr, handlers: list[ast.ExceptHandler]) -> bool:
    bound = {
        handler.name
        for handler in handlers
        if handler.name and ast.unparse(handler.type or ast.Constant(None)) not in ATLAS_OWN_WORDS
    }
    return any(isinstance(node, ast.Name) and node.id in bound for node in ast.walk(message))


def _written_as_constant(module: str, message: ast.expr) -> str | None:
    if not all(isinstance(node, _CONSTANT_PARTS) for node in ast.walk(message)):
        return None
    try:
        said = eval(ast.unparse(message), vars(importlib.import_module(module)))
    except (NameError, AttributeError):
        return None  # a local name, not a constant
    return said if isinstance(said, str) else None


@pytest.mark.parametrize("status", [None, 400, 401, 403, 404, 408, 409, 413, 422, 429, 500, 503])
def test_plain_words_for_a_status_name_no_model_company(status: int | None) -> None:
    assert not COMPANY.search(plainly(status)), (
        f"plainly({status}) names a model company: say what happened as Atlas's model, as its "
        "other statuses do."
    )


def test_no_model_error_written_as_a_constant_names_a_model_company() -> None:
    naming = sorted(
        f"{module}:{line}: {said!r}"
        for module, line, message, _ in _messages()
        if (said := _written_as_constant(module, message)) and COMPANY.search(said)
    )
    assert naming == [], (
        f"{naming} name the company behind a model to the user: say it as Atlas's model, and "
        "leave the company's name to the call's Trace (or ModelNotSetUp's cause=)."
    )


def test_no_model_error_carries_the_words_of_the_error_it_was_raised_for() -> None:
    carrying = sorted(
        f"{module}:{line}"
        for module, line, message, handlers in _messages()
        if _carries_the_error(message, handlers)
    )
    assert carrying == [], (
        f"{carrying} pass a caught error's own words on to the user: give the ModelError plain "
        "words of Atlas's (`model_errors.plainly(status)`, or a constant), and let the Trace keep "
        "the error; an error whose words are Atlas's own goes in ATLAS_OWN_WORDS here with where."
    )
