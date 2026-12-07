"""The rules the harness reads of how a run counts a call, as its tool declares it where it
registers (`declarations.InARun`): a call that is progress for the loop guards (`makes_progress`),
and one that only keeps Atlas's own records (`keeps_records`)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from atlas.tools import declarations
from atlas.tools.acts import acts
from atlas.tools.declarations import holds


def makes_progress(name: str, args: Mapping[str, Any]) -> bool:
    """Whether a working call of the tool named `name` is progress for the loop guards: it acts
    for the user (`acts`), or changes something as its tool declares (`InARun.progress`)."""
    return acts(name, args) or holds(declarations.in_a_run(name).progress, dict(args))


def keeps_records(name: str, args: Mapping[str, Any]) -> bool:
    """Whether the call only keeps Atlas's own records, as its tool declares
    (`InARun.keeps_records`)."""
    return holds(declarations.in_a_run(name).keeps_records, dict(args))
