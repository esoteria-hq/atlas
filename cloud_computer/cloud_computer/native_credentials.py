"""Trusted AT-SPI metadata audit; never read entry text, credential values or screenshots."""

import importlib
import re
import sys
from typing import Any


# This entry point runs with Debian's Python/AT-SPI bindings, outside task sandboxes.
# Binding errors exit nonzero; the caller treats every unavailable audit as protected.
def safe(app_name: str) -> bool:
    api: Any = importlib.import_module("pyatspi")
    desktop: Any = api.Registry.getDesktop(0)
    verified = app_name == "browser"
    if desktop.childCount > 32:
        return False
    for index in range(min(desktop.childCount, 32)):
        app: Any = desktop.getChildAtIndex(index)
        name = str(app.name).lower()
        matching = name in {"soffice", "libreoffice"} if app_name == "soffice" else name == app_name
        if name in {"google chrome", "chromium", "chrome"}:
            continue  # The service verifies Chrome through its DOM.
        collection: Any = app.queryCollection()
        # Search the toolkit's complete subtree; do not enumerate millions of spreadsheet cells.
        password: Any = collection.createMatchRule(
            api.StateSet(),
            collection.MATCH_ALL,
            [],
            collection.MATCH_ALL,
            [api.ROLE_PASSWORD_TEXT],
            collection.MATCH_ANY,
            [],
            collection.MATCH_ALL,
            False,
        )
        if collection.getMatches(password, collection.SORT_ORDER_CANONICAL, 1, True):
            return False
        labels: Any = collection.createMatchRule(
            api.StateSet(),
            collection.MATCH_ALL,
            [],
            collection.MATCH_ALL,
            [api.ROLE_LABEL],
            collection.MATCH_ANY,
            [],
            collection.MATCH_ALL,
            False,
        )
        found: Any = collection.getMatches(labels, collection.SORT_ORDER_CANONICAL, 513, True)
        if len(found) > 512 or any(
            re.search(
                r"password|passcode|one.time|verification code|api.key|sign.in|log.in",
                str(label.name),
                re.IGNORECASE,
            )
            for label in found
        ):
            return False
        if matching and app.childCount:
            verified = True
    return verified


if __name__ == "__main__":
    sys.exit(0 if safe(sys.argv[1]) else 1)
