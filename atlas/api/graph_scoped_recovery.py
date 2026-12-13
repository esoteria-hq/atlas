"""Selected Teams and transcript collections keep independent page positions and item hashes."""

from urllib.parse import unquote, urlsplit

from atlas.api import graph_current, graph_mail_recovery
from atlas.connections.reach import Reach
from atlas.integrations import graph_pages
from atlas.integrations.errors import ProviderError
from atlas.integrations.graph_event_bindings import Binding
from atlas.integrations.url_parts import segment
from atlas.store import passed_over, source_positions

MARKER = "scoped:v1"


def item_key(key: str, resource: str) -> str:
    return key + ":scoped:" + resource


def page_link(bound: Binding, link: str) -> str:
    parsed = urlsplit(link)
    if (
        parsed.scheme != "https"
        or parsed.netloc != "graph.microsoft.com"
        or unquote(parsed.path) != "/v1.0/" + bound.resource
        or parsed.fragment
    ):
        raise ProviderError(
            "failed", "Graph returned a continuation outside the selected resource."
        )
    return link


async def read(
    reach: Reach, bound: Binding, key: str, position: source_positions.Position | None
) -> graph_mail_recovery.RecoveryPage:
    """One page per pass; hashes and the cursor commit after page observations are retained.
    Teams messages come newest first, so their first pass records only the newest page and
    later passes stop at the first page holding a message already seen."""
    cursor = position.cursor if position else None
    found = await reach.call(
        lambda token: graph_pages.get(
            reach.http,
            token,
            page_link(bound, cursor) if cursor else "/" + bound.resource,
            None if cursor else {"$top": 20},
        )
    )
    baseline = bool(position and position.marker == MARKER)
    if not baseline and not cursor:
        passed_over.first_read(
            reach.using.database,
            reach.connection.id,
            reach.connection.provider,
            bound.product,
            bound.resource,
            now=reach.now(),
        )
    resources: list[str] = []
    states: dict[str, str] = {}
    seen = False
    for item in found.get("value", []):
        identifier = item.get("id")
        if not isinstance(identifier, str) or not identifier:
            continue

        resource = bound.resource + "/" + segment(identifier)
        digest = graph_current.fingerprint(item)
        previous = source_positions.find(
            reach.using.database, reach.connection.id, item_key(key, resource)
        )
        if baseline and (previous is None or previous.marker != digest):
            resources.append(resource)
        seen = seen or previous is not None
        states[resource] = digest
    next_link = found.get("@odata.nextLink")
    if next_link is not None:
        if not isinstance(next_link, str):
            raise ProviderError("failed", "Graph returned an invalid continuation.")
        next_link = page_link(bound, next_link)
    if bound.product == "teams" and (seen or not baseline):
        next_link = None
    return graph_mail_recovery.RecoveryPage(
        MARKER if not next_link or baseline else None, next_link, resources, states=states
    )


def save(reach: Reach, key: str, page: graph_mail_recovery.RecoveryPage, now: float) -> None:
    for resource, digest in page.states.items():
        source_positions.save(
            reach.using.database,
            reach.connection.id,
            item_key(key, resource),
            digest,
            None,
            now,
            again_at=source_positions.UNTIL_WOKEN,
        )
