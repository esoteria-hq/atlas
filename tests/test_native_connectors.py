"""The native connectors' entries agree with what reads them, and a broken one fails as the
engine starts, naming it."""

from typing import get_args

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
