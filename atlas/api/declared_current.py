"""Declared reads validate schemas, exact identities and owned completion provenance."""

import sqlite3
from dataclasses import replace
from typing import Any, cast

from atlas.api import business_observers, declared_values, source_authority
from atlas.apps import app_named, switched_off
from atlas.authority import AuthorityChanged
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_catalogue import FinanceAction, checked
from atlas.proactive import declared_sources
from atlas.store import declared_watches, observations, tasks

_SENSITIVE = {
    "token",
    "secret",
    "password",
    "authorization",
    "apikey",
    "secretkey",
    "cardnumber",
    "cvv",
    "cvc",
    "pan",
    "routingnumber",
    "accountnumber",
    "bankaccountnumber",
    "paymentcredentials",
}


def without_credentials(value: object, *, parent: str = "") -> object:
    if isinstance(value, dict):
        result: dict[str, object] = {}
        for key, item in cast(dict[str, Any], value).items():
            name = key.replace("_", "").replace("-", "").lower()
            if (
                name in _SENSITIVE
                or any(
                    part in name
                    for part in (
                        "token",
                        "secret",
                        "password",
                        "credential",
                        "authorization",
                        "apikey",
                    )
                )
                or name == "number"
                and parent in {"card", "virtualcard", "account", "bankaccount", "paymentmethod"}
            ):
                continue
            result[key] = without_credentials(item, parent=name)
        return result
    if isinstance(value, list):
        return [without_credentials(item, parent=parent) for item in cast(list[object], value)]
    return value


async def definition(reach: Reach, capability: declared_sources.Capability) -> dict[str, Any]:
    if reach.connection.provider != capability.provider or switched_off(capability.provider):
        raise ProviderError("not_allowed", "This provider or resource capability is unavailable.")
    if capability.finance:
        action = reach.finance().catalogue.action(capability.action)
        if action is None or action.kind != "read":
            raise ProviderError("not_allowed", "This exact free finance read is unavailable.")
        if not set(action.scopes).issubset(reach.connection.scopes):
            raise ProviderError("not_allowed", "Current finance read permissions are missing.")
        return action.arguments
    app = app_named(capability.provider)
    if (
        not app
        or capability.action not in app.free
        or any(credit.action == capability.action for credit in app.credits)
    ):
        raise ProviderError("not_allowed", "Background observation cannot spend credits or mutate.")
    listed = await reach.apps().actions(reach)
    action = next((a for a in listed if a.id == capability.action), None)
    if action is None:
        raise ProviderError(
            "not_allowed", "The current provider does not offer this declared read."
        )
    return action.input_schema


def arguments(
    schema: dict[str, Any], capability: declared_sources.Capability, resource: str
) -> dict[str, Any]:
    properties = cast(dict[str, Any], schema.get("properties") or {})
    field = cast(dict[str, Any], properties.get(capability.parameter) or {})
    if not field:
        raise ProviderError("not_allowed", "The current exact-resource schema is unsupported.")
    identity = resource
    parent_arguments: dict[str, object] = {}
    if capability.parent_parameter:
        parent, separator, identity = resource.partition(":")
        if not separator or not parent or not identity:
            raise ProviderError("not_allowed", "Select exact workflow:execution identity.")
        parent_arguments[capability.parent_parameter] = parent
    identifier: str | int = identity
    if field.get("type") == "integer":
        if not identity.isdigit():
            raise ProviderError(
                "not_allowed", "This provider requires a numeric resource identity."
            )
        identifier = int(identity)
    given = {**capability.defaults, **parent_arguments, capability.parameter: identifier}
    checked(
        FinanceAction(capability.action, "read", "Declared free read", "", arguments=schema), given
    )
    return given


async def read(
    reach: Reach, capability: declared_sources.Capability, resource: str
) -> dict[str, object]:
    schema = await definition(reach, capability)
    given = arguments(schema, capability, resource)
    answer = (
        await reach.finance().read(reach, capability.action, given)
        if capability.finance
        else await reach.apps().run(reach, capability.action, given)
    )
    observed = [declared_values.at(answer, path) for path in capability.paths]
    identity = resource.partition(":")[2] if capability.parent_parameter else resource
    parent_matches = not capability.parent_parameter or (
        declared_values.at(answer, "execution.workflowId") == resource.partition(":")[0]
    )
    if not parent_matches or not any(
        str(value) == identity for value in observed if value is not None
    ):
        raise ProviderError(
            "not_allowed", "The current returned record does not match the exact source identity."
        )
    return {
        "provider": capability.provider,
        "capability": capability.name,
        "resource": resource,
        "current_record": without_credentials(answer),
        "complete_history": False,
        "read_action": capability.action,
        "instruction": (
            "Current role-limited evidence is not a new permission to "
            "spend, send or move money. A returned email is not verification; "
            "missing fields, historical coverage and rates remain unknown."
        ),
    }


def owner_current(database: sqlite3.Connection, task_id: str | None) -> bool:
    """Owned watches require a retained unstopped origin; unowned free reads remain valid."""
    if task_id is None:
        return True
    owner = tasks.find(database, task_id)
    return owner is not None and not owner.stop_requested and not owner.superseded


def live(using: Using, watch: declared_watches.Watch) -> bool:
    current = declared_watches.find(
        using.database, watch.connection_id, watch.capability, watch.resource
    )
    return bool(
        current == watch
        and source_authority.current(using.database, watch.connection_id, watch.grants)
        and owner_current(using.database, watch.owner_task_id)
    )


def scoped(reach: Reach, watch: declared_watches.Watch) -> Reach:
    previous = reach.using.before_request

    def authorize() -> None:
        if previous:
            previous()
        if not live(reach.using, watch):
            raise AuthorityChanged("The declared resource selection or originating work changed.")

    return replace(reach, using=replace(reach.using, before_request=authorize))


async def observation(
    using: Using, observation: observations.Observation
) -> dict[str, object] | None:
    if observation.resource.startswith("campaign.receipt:"):
        from atlas.api import campaign_observation_context

        original = reach_by_id(using, observation.connection_id)
        reach = business_observers.guarded(original) if original else None
        return await campaign_observation_context.current(reach, observation) if reach else None
    if observation.resource.startswith("link.purchase:"):
        from atlas.api import declared_lifecycle

        return declared_lifecycle.current(using, observation)
    name, resource = observation.resource.split(":", 1)
    capability = declared_sources.find(name)
    watch = declared_watches.find(using.database, observation.connection_id, name, resource)
    if not capability or not watch or not live(using, watch):
        return None
    if watch.revision != observations.admission_of(observation).binding_revision:
        return None
    original = reach_by_id(using, observation.connection_id)
    reach = business_observers.guarded(original) if original else None
    if reach is None:
        return None
    answer = await read(scoped(reach, watch), capability, resource)
    return answer if live(using, watch) else None
