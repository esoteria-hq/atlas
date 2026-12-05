"""What a chat run is offered here: the chat toolset's tools whose check passes."""

from atlas.tools.registry import assemble_tools

_REDDIT_UNCONNECTED = frozenset({"SearchReddit", "ListSubredditPosts"})


def offered_in_chat() -> list[str]:
    return [tool["name"] for tool in assemble_tools("chat", unserved=_REDDIT_UNCONNECTED)[0]]
