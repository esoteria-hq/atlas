"""`wire.json`, the service's wire as the engine reads it, is fresh from the route table, and its
examples set every field the engine could read."""

from pydantic import BaseModel

from cloud_computer import wire
from cloud_computer.wire_examples import EXAMPLES


def test_the_wire_file_is_fresh() -> None:
    assert wire.WIRE.read_text() == wire.rendered(), (
        "cloud_computer/wire.json is stale: run `uv run python -m cloud_computer.wire` in "
        "cloud_computer/ and commit it"
    )


def test_every_route_answers_and_refuses_with_a_published_schema() -> None:
    published = wire.contract()

    refs = [
        ref
        for route in published["routes"].values()
        for ref in [route["request"], *route["answers"]]
        if ref is not None
    ] + published["refusals"]
    assert {ref.removeprefix("#/$defs/") for ref in refs} <= set(published["$defs"]), (
        "give each route's request and answers a Pydantic model in a contracts module, then run"
        " `uv run python -m cloud_computer.wire` in cloud_computer/"
    )


def test_each_example_sets_every_field() -> None:
    def unset(model: BaseModel, at: str) -> list[str]:
        missing = [
            f"{at}.{name}"
            for name in type(model).model_fields
            if name not in model.model_fields_set
        ]
        for name in model.model_fields_set:
            value = getattr(model, name)
            for index, each in enumerate(value if isinstance(value, list) else [value]):  # pyright: ignore[reportUnknownArgumentType] - the published wire is untyped JSON
                if isinstance(each, BaseModel):
                    missing += unset(each, f"{at}.{name}[{index}]")
        return missing

    assert [
        field for example in EXAMPLES for field in unset(example, type(example).__name__)
    ] == [], (
        "set these fields in their example in cloud_computer/wire_examples.py: an example is one"
        " full answer"
    )
