"""Every Atlas wire model refuses fields it doesn't name (`extra="forbid"`), a model one of its
fields holds among them (a nested model, a list's or a union's); only signed provider envelopes,
which validate what Atlas reads and ignore a provider's extensions, don't (atlas/api/AGENTS.md)."""

import importlib
import inspect
import pkgutil
import typing
from collections.abc import Iterator

from pydantic import BaseModel

from atlas.api import contracts

# The signed external provider envelopes, by name: Gmail's Pub/Sub, Graph, Linear, Slack and Meta.
PROVIDER_ENVELOPES = frozenset(
    {
        "google_events.GmailNotice",
        "google_events.PubSubEnvelope",
        "google_events.PubSubMessage",
        "graph_events.GraphEnvelope",
        "graph_events.GraphNotification",
        "linear_events.LinearIssueEvent",
        "linear_events.LinearIssueEventData",
        "linear_events.LinearRevokedEvent",
        "messaging_callbacks.MetaChallenge",
        "slack_events.SlackAuthorization",
        "slack_events.SlackEnvelope",
        "slack_events.SlackMembershipEvent",
        "slack_events.SlackMessageData",
        "slack_events.SlackMessageEvent",
    }
)


def _named(model: type[BaseModel]) -> str:
    return f"{model.__module__.removeprefix(contracts.__name__ + '.')}.{model.__qualname__}"


def _contract_models() -> Iterator[type[BaseModel]]:
    for found in pkgutil.iter_modules(contracts.__path__):
        module = importlib.import_module(f"{contracts.__name__}.{found.name}")
        for value in vars(module).values():
            if (
                inspect.isclass(value)
                and issubclass(value, BaseModel)
                and value.__module__ == module.__name__
            ):
                yield value


def _models_in(
    annotation: object, aliases: frozenset[int] = frozenset()
) -> Iterator[type[BaseModel]]:
    """The models a field's type holds: itself, a list's or a dict's, a union's, a `type X`'s."""
    if inspect.isclass(annotation) and issubclass(annotation, BaseModel):
        yield annotation
    for argument in typing.get_args(annotation):
        yield from _models_in(argument, aliases)
    value = getattr(annotation, "__value__", None)
    if value is not None and id(annotation) not in aliases:
        yield from _models_in(value, aliases | {id(annotation)})


def reachable() -> set[type[BaseModel]]:
    """Every model in `contracts/`, and every model their fields hold, wherever it is defined."""
    seen: set[type[BaseModel]] = set()
    waiting = list(_contract_models())
    while waiting:
        model = waiting.pop()
        if model not in seen:
            seen.add(model)
            for field in model.model_fields.values():
                waiting.extend(_models_in(field.annotation))
    return seen


def test_every_atlas_contract_model_forbids_extra_fields() -> None:
    models = reachable()
    lenient = sorted(
        _named(model)
        for model in models
        if model.model_config.get("extra") != "forbid" and _named(model) not in PROVIDER_ENVELOPES
    )

    assert {_named(model) for model in models} >= PROVIDER_ENVELOPES, "an envelope that is gone"
    assert lenient == [], (
        f"Contract models that take fields they don't name: {lenient}. Give each"
        ' `model_config = ConfigDict(extra="forbid")`; only a signed provider envelope, which'
        " ignores a provider's extensions, is named in PROVIDER_ENVELOPES instead"
    )
