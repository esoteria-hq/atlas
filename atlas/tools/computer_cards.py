"""How work on the cloud computer reads on its card when the user reviews it (`action_cards`): the
parts the cards of its tools share, each tool declaring its own card where it registers (a step on
a web page, a command, a skill's helper), and an input to a native app, whose card reads by its
action. A page's title and field come from what the engine saw of the target before the scope
check."""

from atlas.tools.action_cards import APPLY, ActionCard, Call, Line

# The app every card of the cloud computer names, and the page and field a page step acts on.
APP = "Cloud computer"
PAGE = Line("Page", "target.title")
FIELD = Line("Field", "target.label")

# What a native app input's yes does, by its action.
_INPUTS = {
    "click": "Click",
    "double_click": "Double-click",
    "right_click": "Right-click",
    "drag": "Drag",
    "type": "Type",
    "key": "Press",
    "scroll": "Scroll",
}


def native_input(call: Call) -> ActionCard:
    """One input to an app on the cloud computer, said by what it is for."""
    return ActionCard(
        APP,
        "{intent|Work in an app on your cloud computer}",
        _INPUTS.get(str(call.arguments.get("action")), APPLY),
        (
            Line("What", "intent"),
            Line("Types", "text"),
            Line("Key", "key"),
            Line("Scrolls", "direction"),
        ),
        ("observation_id", "action", "x", "y", "to_x", "to_y"),
    )
