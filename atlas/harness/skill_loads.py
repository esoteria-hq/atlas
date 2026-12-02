"""The skills a conversation loaded: each successful `Skill` result among its messages, one a
stored session keeps under the old name among them (`atlas.tool_names`)."""

import json
from collections.abc import Iterable
from typing import NamedTuple, cast

from atlas.store.sessions import JsonObject, Message
from atlas.tool_names import current_name


class SkillLoad(NamedTuple):
    name: str
    version: object


def skill_loads(messages: Iterable[Message]) -> list[SkillLoad]:
    """Each skill a `Skill` result in `messages` loaded, in order, with the package version
    it loaded; a search's matches and an error load none."""
    loads: list[SkillLoad] = []
    for message in messages:
        if message.role != "tool" or current_name(message.tool_name or "") != "Skill":
            continue
        try:
            result: object = json.loads(message.content)
        except ValueError:
            continue
        if isinstance(result, dict) and "version" in result:
            fields = cast(JsonObject, result)
            loads.append(SkillLoad(str(fields.get("name")), fields["version"]))
    return loads
