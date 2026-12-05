"""The main instructions' version is a fingerprint of what builds a frozen prompt: a change to any
of its words or code changes it, layout and comments don't, every module the builders take words
or code from is fingerprinted, and the same engine always gives the same one."""

import ast
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

from atlas.harness.prompt_fingerprint import SOURCES, declarations, digest, fingerprint


@pytest.fixture(autouse=True)
def _fingerprinted_now() -> None:
    # The version is worked out once a process; a test run before these that registered a
    # tool for a while (tests/api/test_ws_canvas_live.py) may have worked it out then.
    fingerprint.cache_clear()


# The modules a source imports from that only hand the builders state, never words or rules of
# their own: what is true when a prompt is frozen reaches it as it is then, and memory, the
# Rolodex, the profile's connections and config.yaml change without any new engine.
STATE_ONLY: dict[str, str] = {
    "atlas.config": "config.yaml's settings and the key file",
    # Its switches are part of the prompt version itself (`prompt.prompt_version`).
    "atlas.config_coding_agents": "config.yaml's switches for the user's own coding agents",
    # The slim prompt is part of the prompt version itself (`prompt.prompt_version`).
    "atlas.model_providers": "which prompt the user's chat reads on their own model's provider",
    "atlas.paths": "where the profile's files are",
    "atlas.browsing_place": "where config.yaml says Atlas browses",
    "atlas.config_profile": "whether a gateway serves the profile, or it is self-hosted",
    "atlas.home_paths": "the cloud computer's folders' names",
    "atlas.store": "the profile's stored rows",
    "atlas.memory": "the user's memory as it is when the prompt is frozen",
    "atlas.source_evidence": "where a stored message's facts came from",
    "atlas.time_zones": "the time zone database",
    "atlas.browser_state": "which browser tools the profile has",
    "atlas.tool_names": "the tools' old names, which a rebuild re-pins on its own",
    # How a rebuild re-pins a kind's tools (`kind_tools`) is the registry's too: a change to it
    # alone takes effect at the next rebuild another change brings.
    "atlas.tools.registry": "the tool declarations, fingerprinted as declared",
    "atlas.tools.declarations": "the tool declarations, fingerprinted as declared",
    # `on_the_line` takes a card's quiet off a run's tools there, never stored.
    "atlas.tools.added_fields": "what each run is offered beyond the declared parameters",
    "atlas.tools.tool_context": "what a tool call is handed",
    "atlas.tools.research_and_lookups": "the research sources and lookups the profile is offered",
    "atlas.tools.skill_guides": "the profile's connectors and their guides",
    "atlas.skills": "the skills the profile has when the prompt is frozen",
    "atlas.sales_apps": "the apps the profile can connect",
    "atlas.hosted_mcp_catalog": "the vendor MCP servers the profile can connect",
}


def _sources() -> dict[str, str]:
    return {name: _text(name) for name in SOURCES}


def _text(name: str) -> str:
    spec = importlib.util.find_spec(name)
    assert spec is not None and spec.origin is not None
    return Path(spec.origin).read_text()


def _words_changed(text: str) -> str:
    """The module with its first string outside a docstring or an f-string said differently."""
    tree = ast.parse(text)
    skipped = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
    } | {
        id(part)
        for node in ast.walk(tree)
        if isinstance(node, ast.JoinedStr)
        for part in ast.walk(node)
    }
    words = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and len(node.value) > 3
        and id(node) not in skipped
    )
    words.value = f"{words.value}\u00a7"
    return ast.unparse(tree)


def test_the_version_is_the_fingerprint_of_the_sources_and_the_tools() -> None:
    assert fingerprint() == digest(_sources(), declarations())
    assert len(fingerprint()) == 16 and "+" not in fingerprint()


@pytest.mark.parametrize("name", SOURCES)
def test_changing_any_words_a_source_says_changes_the_version(name: str) -> None:
    sources = _sources()
    # Written out again from its syntax, the module is the same to the fingerprint.
    again = {**sources, name: ast.unparse(ast.parse(sources[name]))}
    assert digest(again, declarations()) == fingerprint()

    changed = {**sources, name: _words_changed(sources[name])}

    assert digest(changed, declarations()) != fingerprint()


def test_changing_a_rule_in_the_builders_changes_the_version() -> None:
    sources = _sources()
    builder = sources["atlas.harness.prompt"]
    assert 'if "UpdateOpenItems" in names' in builder
    changed = builder.replace('if "UpdateOpenItems" in names', 'if "UpdateOpenItems" not in names')

    assert digest({**sources, "atlas.harness.prompt": changed}, declarations()) != fingerprint()


def test_a_tools_declared_words_are_part_of_the_version() -> None:
    declared = declarations()
    assert '"SendEmail"' in declared

    assert digest(_sources(), declared.replace("email", "e-mail", 1)) != fingerprint()


def test_comments_docstrings_and_layout_leave_the_version_as_it_is() -> None:
    sources = _sources()
    builder = sources["atlas.harness.prompt"]
    relaid = '"""Another first line."""\n# A new comment.\n' + builder.split('"""', 2)[2].replace(
        "\n\n\ndef ", "\n\n\n# Said again.\ndef "
    )

    assert digest({**sources, "atlas.harness.prompt": relaid}, declarations()) == fingerprint()


def test_a_fresh_engine_gives_the_same_version() -> None:
    run = subprocess.run(
        [
            sys.executable,
            "-c",
            "from atlas.harness.prompt_fingerprint import fingerprint; print(fingerprint())",
        ],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "PYTHONHASHSEED": "7"},
    )

    assert run.stdout.strip() == fingerprint()


def _origin(module: str, name: str) -> str:
    """The module that defines `name` as `module` offers it, following re-exports."""
    if importlib.util.find_spec(f"{module}.{name}") if _is_package(module) else None:
        return f"{module}.{name}"
    tree = ast.parse(_text(module))
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and (offered := _absolute(node, module)):
            for alias in node.names:
                if (alias.asname or alias.name) == name:
                    return _origin(offered, alias.name)
    return module


def _is_package(module: str) -> bool:
    spec = importlib.util.find_spec(module)
    return spec is not None and spec.submodule_search_locations is not None


def _absolute(node: ast.ImportFrom, inside: str) -> str | None:
    """The module `node` imports from, as an absolute name: a relative import (`from .titles
    import named`) resolved against `inside`'s package."""
    if node.level == 0:
        return node.module
    package = inside if _is_package(inside) else inside.rpartition(".")[0]
    return importlib.util.resolve_name("." * node.level + (node.module or ""), package)


def _taken_from(source: str) -> set[str]:
    """Every module of Atlas's that `source` takes a name from, anywhere in it, relative imports
    included."""
    taken: set[str] = set()
    for node in ast.walk(ast.parse(_text(source))):
        if isinstance(node, ast.ImportFrom) and (module := _absolute(node, source)):
            if module.startswith("atlas"):
                taken |= {_origin(module, alias.name) for alias in node.names}
        elif isinstance(node, ast.Import):
            taken |= {alias.name for alias in node.names if alias.name.startswith("atlas")}
    return taken


def _state_only(module: str) -> bool:
    return any(module == kept or module.startswith(kept + ".") for kept in STATE_ONLY)


def test_every_module_the_builders_take_words_or_rules_from_is_fingerprinted() -> None:
    unaccounted = {
        f"{source} takes from {module}"
        for source in SOURCES
        for module in _taken_from(source)
        if module not in SOURCES and not _state_only(module)
    }

    assert not unaccounted, (
        "Add each to prompt_fingerprint.SOURCES, or to STATE_ONLY with why it never shapes a "
        f"prompt's words: {sorted(unaccounted)}"
    )
