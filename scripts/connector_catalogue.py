"""Write the engine's connector catalogue (tests/api/connector_catalogue.json): every connector as
connector.list sends it from a server that can sign in to each (`api.connectors.connector_view`),
one a line, cut to the fields the desktop's fake catalogue carries.

The desktop's fake engine lists its own copy of the catalogue (`desktop/tests/renderer/
fake-catalogue.ts`), and its tests check every entry there matches the engine's with the same id
(`desktop/tests/renderer/connector-catalogue.test.ts`), so the Connectors page's tests show the
words the user sees; `tests/scripts/test_connector_catalogue.py` fails when the file is stale.
A finance connector is in it whether or not a profile switched it off.
Run `uv run python scripts/connector_catalogue.py` after changing a connector's tile."""

import json
from pathlib import Path

from atlas.api.connectors import connector_view, connectors

CATALOGUE = Path(__file__).resolve().parent.parent / "tests" / "api" / "connector_catalogue.json"

# What the fake works out per test, from the providers (an own app among them) and connections it
# is given, and the why counted from one user's Glances, which no catalogue for every user carries.
NOT_IN_THE_FAKE = ("offered", "connections", "why", "own_app")


def render() -> str:
    """The catalogue as the engine has it now, one entry a line, in the page's order."""
    entries = (
        connector_view(connector, signs_in=True, connections=[]).model_dump(
            mode="json", exclude=set(NOT_IN_THE_FAKE)
        )
        for connector in connectors()
    )
    lines = (json.dumps(entry, sort_keys=True, ensure_ascii=False) for entry in entries)
    return "[\n" + ",\n".join(lines) + "\n]\n"


if __name__ == "__main__":
    CATALOGUE.write_text(render())
