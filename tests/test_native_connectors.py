"""The native connectors' entries agree with what reads them: the wire names each one, and each app
of the apps table, by how it connects; and a native connector that signs in with no sign-in, or
has no clients, fails as the engine starts, naming it."""

import importlib
from dataclasses import replace
from typing import get_args

import pytest

from atlas import native_connectors
from atlas.api.contracts.connections import KeyProvider, Provider, SignInOrKeyProvider
from atlas.apps import APPS
from atlas.native_connectors import NATIVE_CONNECTORS, NativeConnector, Tile


def _differ(named_by_the_wire: tuple[str, ...], expected: set[str]) -> str:
    named = set(named_by_the_wire)
    missing, extra = sorted(expected - named), sorted(named - expected)
    return f"the wire lacks {missing} and names {extra} too" if missing or extra else ""


def test_the_wire_names_each_connector_by_how_it_connects() -> None:
    signs_in = {c.id for c in NATIVE_CONNECTORS if c.signs_in}
    signs_in |= {app.id for app in APPS if app.connects_by != "key"}
    takes_a_key = {c.id for c in NATIVE_CONNECTORS if c.takes_a_key}
    takes_a_key |= {app.id for app in APPS if app.connects_by == "key"}
    either = {c.id for c in NATIVE_CONNECTORS if c.connects_by == "sign_in_or_key"}

    assert _differ(get_args(Provider.__value__), signs_in) == ""
    assert _differ(get_args(KeyProvider.__value__), takes_a_key) == ""
    assert _differ(get_args(SignInOrKeyProvider.__value__), either) == ""


_PIGEON = NativeConnector(
    id="pigeon",
    name="Pigeon",
    connects_by="sign_in",
    tile=Tile(shelf="chat", line="Messages by bird", reads="your birds", may_draft=None),
)
_WITH_PIGEON = (*NATIVE_CONNECTORS, _PIGEON)


@pytest.mark.parametrize("module", ["atlas.integrations.providers", "atlas.connections.reach"])
def test_a_native_connector_its_layer_lacks_fails_as_the_layer_loads_naming_it(
    module: str,
) -> None:
    loaded = importlib.import_module(module)
    loaded.check_against(NATIVE_CONNECTORS)

    with pytest.raises(ValueError, match="pigeon"):
        loaded.check_against(_WITH_PIGEON)


def test_a_native_connector_named_twice_fails() -> None:
    twice = (*NATIVE_CONNECTORS, replace(NATIVE_CONNECTORS[0], name="Again"))

    with pytest.raises(ValueError, match="repeated"):
        native_connectors.check_entries(twice)
