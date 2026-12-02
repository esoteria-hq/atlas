"""The `summary` argument of the tools that save a file as the user's document (WriteDocument,
WriteDoc, PublishFile): the one line Atlas writes on what the file says, kept beside it
(`store.document_summaries`) and shown under its title on its Documents card
(.scratch/home-today-output/issues/04)."""

from atlas.tools.registry import JsonObject

SUMMARY: JsonObject = {
    "type": "string",
    "description": (
        "One line on what the file says, in the user's terms, which they read under its title in"
        " Documents."
    ),
}
