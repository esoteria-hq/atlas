"""A contract field's set of words or union of models is a named `type X = ...` in its contracts
module, so the desktop's generated.ts names it too instead of writing it out where it is used."""

import types
from typing import Annotated, Literal, TypeAliasType, Union, get_args, get_origin

from pydantic import BaseModel

from tests.api.test_contracts_forbid_extra import contract_models, named


def _inline(annotation: object) -> list[str]:
    """What of a field's type is a set of words or a union of models written out in place."""
    if isinstance(annotation, TypeAliasType):
        return []
    origin, arguments = get_origin(annotation), get_args(annotation)
    if origin is Literal:
        return ["a Literal of several words"] if len(arguments) > 1 else []
    if origin is Annotated:
        return _inline(arguments[0])
    found: list[str] = []
    if origin in (Union, types.UnionType):
        models = [a for a in arguments if isinstance(a, type) and issubclass(a, BaseModel)]
        if len(models) > 1:
            found.append("a union of models")
    for argument in arguments:
        found += _inline(argument)
    return found


def _unnamed() -> dict[str, list[str]]:
    return {
        f"{named(model)}.{name}": inline
        for model in contract_models()
        for name, field in model.model_fields.items()
        if name in model.__dict__.get("__annotations__", {})
        if (inline := _inline(field.annotation))
    }


def test_every_contract_union_and_set_of_words_has_a_name() -> None:
    unnamed = _unnamed()

    assert unnamed == {}, (
        f"Name each of these in its contracts module, `type X = Literal[...]` or `type X = A | B`,"
        f" and annotate the field with X, so generated.ts names it too: {unnamed}"
    )
