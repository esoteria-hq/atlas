"""What a chat run is offered here: the chat toolset's tools whose check passes. No test names a
cloud computer or sets a Tavily key unless it means to, so the browser and web tools are offered
only where a test asks; and no test connects Reddit, so its news tools stay in the catalog rather
than sent (`registry.unserved_sent`)."""

from atlas.tools.registry import assemble_tools

_REDDIT_UNCONNECTED = frozenset({"SearchReddit", "ListSubredditPosts"})


def offered_in_chat() -> list[str]:
    return [tool["name"] for tool in assemble_tools("chat", unserved=_REDDIT_UNCONNECTED)[0]]
