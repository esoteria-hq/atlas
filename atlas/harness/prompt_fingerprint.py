"""The main instructions' version: a fingerprint of the code and words that build a session's
frozen prompt and of the tool declarations pinned beside it, so any change to them builds a
stored session's prompt again at its next run, with no version to bump by hand."""

import ast
import hashlib
import importlib.util
import json
from collections.abc import Collection
from functools import cache
from pathlib import Path
from typing import cast

from atlas.tools.registry import declared_now, registered_names

# The modules whose code and words make a frozen prompt, each read as written. A module that a
# source imports from is either here or in `tests/harness/test_prompt_fingerprint.py`'s list of
# modules that only hand the builders state (memory, the Rolodex, config.yaml, the store).
SOURCES: tuple[str, ...] = (
    "atlas.harness.prompt_fingerprint",
    "atlas.harness.frozen_prompt",
    "atlas.harness.prompt",
    "atlas.harness.prompt_text",
    "atlas.harness.prompt_sentences",
    "atlas.harness.chat_prompt",
    "atlas.harness.chat_sections",
    "atlas.harness.nobody_asked_sections",
    "atlas.harness.proactivity_section",
    "atlas.harness.chat_instructions",
    "atlas.harness.slim_chat_prompt",
    "atlas.harness.computer_sections",
    "atlas.harness.compose_instructions",
    "atlas.harness.sending_prompt",
    "atlas.harness.subagent_prompt",
    "atlas.harness.subagent_prompt_text",
    "atlas.harness.subagent_type_text",
    "atlas.harness.coordinator_prompt",
    "atlas.harness.background_prompts",
    "atlas.harness.background_run_text",
    "atlas.harness.run_surface_text",
    "atlas.harness.delegating_prompt",
    "atlas.harness.discovery_prompt",
    "atlas.harness.financial_prompt",
    "atlas.harness.rolodex_prompt",
    "atlas.harness.rolodex_kept",
    "atlas.harness.rolodex_index",
    "atlas.harness.rep_time",
    "atlas.harness.session_context",
    "atlas.tools.instruction_parts",
    "atlas.tools.description_cut",
    "atlas.tools.capabilities",
    "atlas.tools.catalog_hints",
    "atlas.tools.toolsets",
    "atlas.tools.offered_toolsets",
    "atlas.tools.subagent_types",
    # The names Code changes calls the user's own coding agents by.
    "atlas.coding_agent_kinds",
    # What the computer whose files Files reads is called: a Mac, a computer or a PC.
    "atlas.files_computer",
    # The kinds of run, by which the builders pick a prompt and a rebuild re-pins its tools.
    "atlas.store.run_kind",
)


@cache
def fingerprint() -> str:
    """The version stored with each session whose prompt was built now (`prompt.prompt_version`
    adds the token trials switched on): sixteen hex digits over every source's code, its
    docstrings, comments and layout left out, and every registered tool's declared description
    and parameters. The same engine always gives the same one."""
    return digest({name: _source(name) for name in SOURCES}, declarations())


def digest(sources: dict[str, str], declarations: str) -> str:
    """The fingerprint of `sources` (each module's name and text) and `declarations`."""
    hashed = hashlib.sha256()
    for name, text in sorted(sources.items()):
        hashed.update(f"{name}\n{_code(text)}\n".encode())
    hashed.update(declarations.encode())
    return hashed.hexdigest()[:16]


def _source(name: str) -> str:
    spec = importlib.util.find_spec(name)
    assert spec is not None and spec.origin is not None, f"{name} is a module of Atlas's"
    return Path(spec.origin).read_text()


def _code(text: str) -> str:
    """The module's syntax tree, without its docstrings: what it does and says, however it is
    laid out or commented."""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            first = body[0].value if body and isinstance(body[0], ast.Expr) else None
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                node.body = body[1:] or [ast.Pass()]
    return ast.dump(tree)


def declarations() -> str:
    """Every registered tool's description and parameters as declared, and the action words a
    card shows for it, in name order: the tools a session pins are built from them."""
    declared = {
        name: [tool.schema, tool.effects.requested_action]
        for name in sorted(registered_names())
        if (tool := declared_now(name)) is not None
    }
    return json.dumps(declared, sort_keys=True, default=_plain)


def _plain(value: object) -> object:
    if isinstance(value, set | frozenset):
        return sorted(cast(Collection[object], value), key=repr)
    return repr(value)
