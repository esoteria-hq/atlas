"""Which tool calls act for the user: send, save, book, change, make or remember something, so a
Compose answer after one says what happened instead of being words for Tab, as each tool declares
where it registers (`Effects.acts`, `Effects.made_or_sent`)."""

from collections.abc import Mapping

# The registry imports this module, so each rule reads a tool's declaration when it is asked.
from atlas.tools import registry
from atlas.tools.tool_effects import holds


def acts(name: str, arguments: Mapping[str, object]) -> bool:
    """A working call of the tool named `name` with `arguments` carried out something the user
    asked for, as its tool declares (`Effects.acts`): writing Atlas's own Notepad (`notepad/`),
    reading routines or adding a heading to the Rolodex's log never does. By the tool's name now,
    as `registry.effects` reads it."""
    return holds(registry.effects(name).acts, dict(arguments))


def made_or_sent(name: str) -> bool:
    """Whether a working call of the tool named `name` is itself something made or sent for the
    user with no card to carry it (`Effects.made_or_sent`), which keeps a promise."""
    return registry.effects(name).made_or_sent
