"""Pinned Blitz operations and schemas; model arguments never choose a host or path."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from jsonschema import Draft202012Validator

type Body = dict[str, Any]


@dataclass(frozen=True)
class Operation:
    name: str
    method: str
    path: str
    step: str | None
    result: str
    description: str
    parameters: Body

    @property
    def paged(self) -> bool:
        return "max_results" in self.parameters["properties"]

    def validate(self, args: Body) -> None:
        """Refuse unsupported inputs before any supplier call or quote claim."""
        validator = cast(Any, Draft202012Validator)(self.parameters)
        problem = next(iter(validator.iter_errors(args)), None)
        if problem is not None:
            raise ValueError(str(problem.message)[:500])


def _load() -> dict[str, Operation]:
    raw: Body = json.loads(
        Path(__file__).with_name("catalogues").joinpath("blitz.json").read_text()
    )
    return {each["name"]: Operation(**each) for each in raw["operations"]}


OPERATIONS = _load()
