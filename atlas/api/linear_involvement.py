"""Recheck the verified Linear member's current involvement before an ambient investigation."""

from typing import Any, cast

from atlas.connections.reach import Reach
from atlas.integrations import linear
from atlas.integrations.errors import ProviderError

QUERY = """query AtlasIssueInvolvement($id: String!, $after: String) {
  issue(id: $id) { id assignee { id } creator { id }
    subscribers(first: 50, after: $after) { nodes { id } pageInfo { hasNextPage endCursor } }
  }
}"""


async def current(reach: Reach, identifier: str, member: str) -> bool:
    """Check assignee, creator and every subscriber page under Reach's current authority."""
    cursor: str | None = None
    while True:
        result = await reach.call(
            lambda token, cursor=cursor: linear.request(
                reach.http,
                reach.presents(token),
                QUERY,
                {"id": identifier, "after": cursor},
            )
        )
        issue = cast(dict[str, Any], result.get("issue") or {})
        if issue.get("id") != identifier:
            raise ProviderError("not_found", "Linear no longer returns this issue identity.")
        if any(
            cast(dict[str, Any], issue.get(role) or {}).get("id") == member
            for role in ("assignee", "creator")
        ):
            return True
        subscribers = cast(dict[str, Any], issue.get("subscribers") or {})
        if any(
            person.get("id") == member
            for person in cast(list[dict[str, Any]], subscribers.get("nodes", []))
        ):
            return True
        info = cast(dict[str, Any], subscribers.get("pageInfo") or {})
        if not info.get("hasNextPage"):
            return False
        following = info.get("endCursor")
        if not isinstance(following, str) or not following or following == cursor:
            raise ProviderError("failed", "Linear omitted its subscriber continuation.")
        cursor = following
