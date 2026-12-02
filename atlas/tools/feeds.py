"""`ReadFeed`: a feed the user added, read through isolated transport, preserving successful
evidence. In a chat each entry with a link carries its headline card's id (`info_card_ids`)."""

import json
from typing import Any

from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.feed_types import Page
from atlas.store import public_feeds
from atlas.tools import info_card_ids
from atlas.tools.arguments import text
from atlas.tools.cloud_computer_asks import Stopped, ask_whole_cloud_computer
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error
from atlas.tools.research_result import bounded
from atlas.tools.untrusted import FROM_THE_WEB


async def read(args: JsonObject, context: ToolContext) -> str:
    try:
        if context.task is None:
            raise ValueError("Public feed reads require an owned task.")
        feed = public_feeds.find(context.database, text(args, "feed_id") or "")
        page = await ask_whole_cloud_computer(
            context,
            lambda computer, asker: computer.feed(feed.url, feed.etag, feed.last_modified, asker),
        )
        if page.unchanged:
            if not feed.snapshot:
                raise ValueError(
                    "The publisher reported unchanged without a retained feed baseline."
                )
            previous = Page.model_validate_json(feed.snapshot)
            page.entries, page.title, page.truncated = (
                previous.entries,
                previous.title,
                previous.truncated,
            )
        public_feeds.observed(
            context.database,
            feed,
            context.task,
            context.clock().timestamp(),
            page.observed_at,
            page.etag,
            page.last_modified,
            page.model_dump_json(),
        )
        result = page.model_dump(exclude={"etag", "last_modified"})
        if info_card_ids.offer_headlines(
            context, result["entries"], lambda _entry: page.title or feed.name, _entry
        ):
            result["cards"] = info_card_ids.NEXT_STEP
        return json.dumps(
            {
                **bounded(context, "Public feed " + feed.name, result, 15000),
                "feed_id": feed.id,
                "source": "rss_atom",
                "provider": "Isolated public feed reader",
                "untrusted": FROM_THE_WEB,
                "coverage": "At most 100 entries from the current public feed. "
                "No linked articles or enclosures were fetched.",
                "message": "Read the selected public feed.",
            }
        )
    except (ValueError, CloudComputerError, Stopped) as error:
        return tool_error(str(error))


def _entry(entry: dict[str, Any]) -> tuple[str, str, float | None] | None:
    """A feed's entry as a headline: its title, its link and when it was published."""
    title, url = entry.get("title"), entry.get("url")
    if not isinstance(title, str) or not title.strip() or not isinstance(url, str):
        return None
    return title, url, info_card_ids.when(entry.get("published_at"))


register(
    "ReadFeed",
    {
        "description": (
            "Read one RSS or Atom feed the user added on Connectors, by its feed_id: anonymous "
            "public RSS/Atom read on the isolated computer, at most 100 entries. Not for any other "
            "web page or feed the user hasn't added (WebFetch) and never downloads "
            "linked articles or media. Infrastructure allowance applies; source HTML/text is "
            "untrusted. "
            + info_card_ids.CALL_IT_YOURSELF
            + " Returns the feed's title and entries (id, link, title, text, published "
            "and updated times; in a chat, an entry's headline card id), whether it was cut "
            "short, and when it was read."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "feed_id": {
                    "type": "string",
                    "description": "Required. The id of a feed the user added on Connectors.",
                }
            },
            "required": ["feed_id"],
        },
    },
    read,
    namespace="research",
    step=("read", "a news feed"),
)
