"""scripts/connector_catalogue.py: the connector catalogue the desktop's fake engine is checked
against is the engine's catalogue now."""

from connector_catalogue import CATALOGUE, render


def test_the_catalogue_is_the_engines_now() -> None:
    assert CATALOGUE.read_text() == render(), (
        "stale: run `uv run python scripts/connector_catalogue.py`"
    )
