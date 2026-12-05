"""Each tool declares, where it registers, whether a call costs credits and whether it makes a
file. The declarations are checked against the code that charges and publishes, so a new paid
read or a new file-making tool that isn't marked fails here
(docs/adr/2026-11-02-live-canvas-sources-only-read.md)."""

import functools
import inspect
import re
from pathlib import Path
from types import ModuleType

import pytest

import atlas.tools
from atlas.integrations.blitz_catalogue import OPERATIONS
from atlas.tools import declarations
from atlas.tools.registry import Account, makes_file, needs_of, registered_names, spends_credits

assert atlas.tools  # registers every tool

CONNECTIONS = Path(__file__).parents[2] / "atlas" / "connections"
# The connection lines that admit each call as a paid research read (`Reach.research_call`), and
# the kinds of connection whose tools go through them.
PAID_LINES = {"apps", "public_x", "reddit", "scrapecreators", "xquik"}
PAID_KINDS = {"linkedin", "tiktok", "youtube_transcripts", "x_official", "xquik", "reddit"}
# What a tool's own code does when a call spends: Atlas's own lookups charge a confirmed record,
# a Clay or Apollo spend waits on its credits card, and a connected app's action that spends its
# credits proposes the spend.
SPENDS = re.compile(r"\bcharged\(|kind=\"credits\.spend\"|\bpropose_spend\(")
# Tavily's web reads reserve their credits for every tool of a module that reads through it.
TAVILY = "from atlas.integrations.tavily import"
# Atlas's own lookups share one handler; only the operations with a paid step spend.
LOOKUPS = frozenset(OPERATIONS)
PUBLISHES = re.compile(r"published_files\.publish\(|publish_cloud_file\(|publish_pdf_copy\(")


def _handler(name: str) -> object:
    handler: object = declarations._TOOLS[name].handler  # pyright: ignore[reportPrivateUsage] - the test reads every registered tool's handler
    while isinstance(handler, functools.partial):
        handler = handler.func
    return handler


def _reaches(name: str, pattern: re.Pattern[str]) -> bool:
    """Whether the tool's handler, or a function of its module it calls (and so on), matches."""
    handler = _handler(name)
    module = inspect.getmodule(handler)
    assert isinstance(module, ModuleType)
    functions = {
        found: inspect.getsource(function)
        for found, function in vars(module).items()
        if inspect.isfunction(function) and function.__module__ == module.__name__
    }
    seen: set[str] = set()
    waiting = [inspect.getsource(handler)]  # pyright: ignore[reportArgumentType] - every registered handler is a function
    while waiting:
        source = waiting.pop()
        if pattern.search(source):
            return True
        for called, body in functions.items():
            if called not in seen and re.search(rf"\b{re.escape(called)}\(", source):
                seen.add(called)
                waiting.append(body)
    return False


def test_the_paid_research_lines_are_the_ones_whose_tools_are_marked() -> None:
    lines = {
        path.stem for path in CONNECTIONS.glob("*.py") if ".research_call(" in path.read_text()
    }

    assert lines == PAID_LINES


@pytest.mark.parametrize("name", sorted(registered_names() - LOOKUPS))
def test_a_tool_that_spends_credits_says_so(name: str) -> None:
    needs = needs_of(name)
    paid_read = isinstance(needs, Account) and needs.kind in PAID_KINDS
    module = inspect.getmodule(_handler(name))
    web = module is not None and TAVILY in inspect.getsource(module)
    if paid_read or web or _reaches(name, SPENDS):
        assert spends_credits(name), (
            f"{name} spends credits but isn't registered as doing so: register it with "
            "spends_credits=True"
        )


@pytest.mark.parametrize("name", sorted(registered_names()))
def test_a_tool_that_publishes_a_file_says_so(name: str) -> None:
    assert makes_file(name) == _reaches(name, PUBLISHES), (
        f"{name}: register it with makes_file=True exactly when a call of it publishes a file "
        "for download"
    )


def test_atlas_lookups_spend_only_on_their_paid_operations() -> None:
    for operation in OPERATIONS.values():
        assert spends_credits(operation.name) == (operation.step is not None), operation.name
