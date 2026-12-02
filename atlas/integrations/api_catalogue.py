"""A provider's shipped catalogue of API methods: a method as Atlas offers it, finding one by the
rep's words (`words`, which the apps' search matches by too), and a call's URL from its
parameters. Each provider's catalogue module loads its own and says which methods only read and
which Atlas never calls; an app of the apps table reached through its API has its catalogue
loaded by `api_apps`, its sheet saying what runs."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

type Json = dict[str, Any]

EMAIL_SEND_REFUSAL = (
    "Use DraftExternalMessage (platform email) to prepare the email Send card with its final "
    "recipients and message. "
    "Nothing was sent."
)


@dataclass(frozen=True)
class Method:
    id: str
    http_method: str
    # The full URL, with {name} or {+name} for each path parameter.
    url: str
    about: str
    parameters: dict[str, Json]
    # The request body's fields, one level, as "type: what it is".
    body: dict[str, str] | None
    # The product the rep ticks for it on the provider's consent page ("Tasks").
    product: str
    hints: str
    # Runs at once: it changes nothing.
    reads: bool
    # Why Atlas never calls it, or None.
    refused: str | None
    # A word for search to match, such as Google's API name ("sheets").
    family: str = ""
    # Runs at once too: it changes only what the rep alone sees (their labels, folders).
    own: bool = False
    # For a method that makes a file: the answer's field holding the new file's id, and its link
    # with {} for the id. Made where only the rep can see it, it runs at once.
    makes: tuple[str, str] | None = None
    # For a method that edits a file: the parameter naming it. Edits to a file Atlas made, while
    # nobody else can see it, run at once.
    edits: str = ""
    # For a method the provider refuses on a file Atlas didn't make (a Drive comment, which
    # drive.file alone lets Atlas write): the parameter naming the file, and what the model is told
    # when it names another file. Such a call is refused before any card.
    made_only: tuple[str, str] | None = None
    # For a method whose request body is one JSON value rather than fields (Nutshell's JSON Patch
    # operations): the argument holding it. And the content type its body is sent as.
    whole_body: str = ""
    content_type: str = "application/json"
    # Body fields every call of it sends, whatever the call's arguments, which it doesn't take
    # (Smartlead's three campaign statuses, one method on its side).
    sends: Mapping[str, object] = field(default_factory=dict[str, object])
    # For a method of an app whose key travels as a query parameter (`ApiRoute.auth="api_key"`),
    # that takes it in its JSON body instead (ZeroBounce's batch check).
    key_in_body: bool = False
    input_schema: Json | None = None
    query_defaults: Mapping[str, object] = field(default_factory=dict[str, object])


def described(method: Method) -> Json:
    """A method as the model reads it in a search's results: what it does, whether it runs at
    once, each parameter in a line ("query integer required: ...") and its body's fields."""
    parameters = {
        name: " ".join(
            part
            for part in (
                about.get("in", ""),
                about.get("type", ""),
                "required" if about.get("required") else "",
                "repeated" if about.get("repeated") else "",
            )
            if part
        )
        + (f": {about['about']}" if about.get("about") else "")
        for name, about in method.parameters.items()
    }
    return {
        "id": method.id,
        "http_method": method.http_method,
        "about": method.about,
        "runs_at_once": method.reads or method.own,
        "parameters": parameters,
        "body": method.body or {},
    }


class BadCall(ValueError):
    """The parameters don't fit the method; says how, for the model."""


def search(methods: Iterable[Method], query: str, *, limit: int) -> list[Method]:
    """The methods that best match the rep's words, best first; never one Atlas refuses."""
    wanted = words(query)
    scored: list[tuple[float, str, Method]] = []
    for method in methods:
        if method.refused is not None:
            continue
        named = words(method.id) | words(method.family)
        described = words(method.about) | words(method.hints)
        score = sum(3.0 if word in named else 1.0 if word in described else 0.0 for word in wanted)
        if score:
            scored.append((score, method.id, method))
    # On a tie: reading before changing, listing before getting one, the broader method first
    # (transcripts.list before transcripts.entries.list).
    scored.sort(
        key=lambda entry: (
            -entry[0],
            not entry[2].reads,
            "list" not in entry[1].rsplit(".", 1)[-1].lower(),
            entry[1].count("."),
            entry[1],
        )
    )
    return [method for _, _, method in scored[:limit]]


def request(method: Method, parameters: Json) -> tuple[str, Json]:
    """The call's URL (path parameters filled in) and its query parameters. Raises BadCall."""
    unknown = sorted(set(parameters) - set(method.parameters))
    if unknown:
        raise BadCall(f"{method.id} has no parameter {', '.join(unknown)}.")
    missing = sorted(
        name
        for name, about in method.parameters.items()
        if (about.get("required") or about.get("in") == "path") and name not in parameters
    )
    if missing:
        raise BadCall(f"{method.id} needs {', '.join(missing)}.")

    for name, value in parameters.items():
        if method.parameters[name].get("in") == "path" and _climbs(str(value)):
            raise BadCall(f"{name} can't hold '.' or '..' as part of a path.")

    def filled(match: re.Match[str]) -> str:
        # {+name} keeps its slashes (a resource name such as conferenceRecords/c1); {name} is one
        # segment.
        reserved, name = match[1] == "+", match[2]
        return quote(str(parameters[name]), safe="/@:" if reserved else "@:")

    url = re.sub(r"\{(\+?)([A-Za-z0-9_.-]+)\}", filled, method.url)
    query = {
        name: value
        for name, value in parameters.items()
        if method.parameters[name].get("in") == "query"
    }
    return url, query


def _climbs(value: str) -> bool:
    """Whether a path parameter would step out of its place in the URL."""
    return not value or any(part in ("", ".", "..") for part in value.split("/"))


def words(text: str) -> set[str]:
    """The words of `text` as search matches them: camelCase and dashes split, lower case, each
    of two letters or more, a plural or -ing ending taken off."""
    return set(words_in_order(text))


def words_in_order(text: str) -> list[str]:
    """`words`, in the order `text` has them, repeats kept."""
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return [_stem(word) for word in re.findall(r"[a-z0-9]+", spaced.lower()) if len(word) > 1]


def _stem(word: str) -> str:
    for ending in ("ting", "ing", "es", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            return word[: -len(ending)]
    return word
