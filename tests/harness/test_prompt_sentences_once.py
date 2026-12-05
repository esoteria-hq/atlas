"""Every sentence the prompts say is written once: a sentence two places say is one constant they
both build from (`prompt_sentences` when two modules share it), so the copies can't drift."""

import ast
import importlib.util
import re
from collections import defaultdict
from pathlib import Path

from atlas.harness.prompt_fingerprint import SOURCES

# Shorter pieces (a heading's few words, "the user", a tool's name) may repeat.
_SHORTEST = 30


def _written(module: str) -> list[tuple[str, int]]:
    """Each sentence `module` writes in a string, with the line of the string it is in."""
    spec = importlib.util.find_spec(module)
    assert spec is not None and spec.origin is not None
    tree = ast.parse(Path(spec.origin).read_text())
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
    }
    return [
        (sentence.strip(), node.lineno)
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
        for sentence in re.split(r"(?<=[.!?])\s+|\n", node.value)
        if len(sentence.strip()) >= _SHORTEST and " " in sentence.strip()
    ]


def test_no_sentence_of_the_prompts_is_written_twice() -> None:
    where: defaultdict[str, list[str]] = defaultdict(list)
    for module in SOURCES:
        for sentence, line in _written(module):
            where[sentence].append(f"{module.rsplit('.', 1)[1]}:{line}")
    copies = {sentence: places for sentence, places in where.items() if len(places) > 1}

    assert not copies, (
        "Each sentence below is written more than once: make a sentence two modules say one "
        "constant in prompt_sentences.py, and one a module says twice a constant of that module "
        "(a copy that only looks alike is a different sentence: reword one).\n"
        + "\n".join(
            f"{', '.join(places)}: {sentence[:90]}" for sentence, places in sorted(copies.items())
        )
    )
