"""Each provider's catalogue of API methods, one entry per provider: its methods, what it won't call
with a given body, which calls destroy what a file holds, the tips for using its apps, what it
covers, and the hosts its APIs live on."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from atlas.integrations import google_catalogue, microsoft_catalogue
from atlas.integrations.api_catalogue import Method


@dataclass(frozen=True)
class Catalogue:
    methods: Callable[[], dict[str, Method]]
    body_refusal: Callable[[Method, dict[str, Any] | None], str | None]
    # Some of what it reaches that the other tools don't, as the model is told.
    covers: str
    # Whether a host is one of the provider's APIs; a URL anywhere else is refused.
    serves: Callable[[str], bool]
    # Tips for an app's methods, by the methods' family ("docs").
    notes: dict[str, str] = field(default_factory=dict[str, str])
    # The id of the file an edit changes, from its parameters: by default its `edits` parameter.
    edited_file: Callable[[Method, dict[str, Any]], str] = lambda method, parameters: str(
        parameters.get(method.edits, "") if method.edits else ""
    )
    # Whether a call with a body deletes what a file holds, so it keeps its card: by default never.
    destroys: Callable[[Method, dict[str, Any] | None], bool] = lambda method, body: False


# Every provider with a catalogue, in the order the model is offered their tools.
CATALOGUES: dict[str, Catalogue] = {
    "google": Catalogue(
        google_catalogue.methods,
        google_catalogue.body_refusal,
        covers="Meet recordings and transcripts, Sheets and Docs editing and formatting, Tasks,"
        " Forms, Chat, sharing the files Atlas made, labels and more",
        serves=lambda host: host.endswith(".googleapis.com"),
        notes=google_catalogue.NOTES,
        destroys=google_catalogue.destroys,
    ),
    "microsoft": Catalogue(
        microsoft_catalogue.methods,
        microsoft_catalogue.body_refusal,
        covers="Teams chats and channel messages, meeting transcripts, To Do, OneNote, OneDrive"
        " sharing, Excel workbook editing, mail folders and categories and more",
        serves=lambda host: host == "graph.microsoft.com",
        notes=microsoft_catalogue.NOTES,
        edited_file=microsoft_catalogue.edited_file,
    ),
}


def methods(provider: str) -> dict[str, Method]:
    return CATALOGUES[provider].methods()


def body_refusal(provider: str, method: Method, body: dict[str, Any] | None) -> str | None:
    return CATALOGUES[provider].body_refusal(method, body)


def destroys(provider: str, method: Method, body: dict[str, Any] | None) -> bool:
    """Whether calling `method` with `body` deletes what a file holds (a destructive delete), so
    it is no ordinary edit and keeps its card."""
    return CATALOGUES[provider].destroys(method, body)


def edited_file(provider: str, method: Method, parameters: dict[str, Any]) -> str:
    """The provider's id of the file the edit `method` changes, as `parameters` name it; "" for a
    method that edits no file."""
    return CATALOGUES[provider].edited_file(method, parameters)


def notes(provider: str) -> dict[str, str]:
    """Tips for an app's methods, by the methods' family ("docs")."""
    return CATALOGUES[provider].notes
