"""The `summary` argument of the tools that save a file as the user's document: the one line Atlas
writes on what the file says."""

from atlas.tools.registry import JsonObject

SUMMARY: JsonObject = {
    "type": "string",
    "description": (
        "One line on what the file says, in the user's terms, which they read under its title in"
        " Documents."
    ),
}
