"""GetUserVoice: how the user writes, as Atlas learned it from their sent mail and their edits to
its drafts, read fresh on each call so a correction on What Atlas knows reaches a conversation
already going."""

import json
from datetime import UTC, datetime

from atlas.memory import your_voice
from atlas.tools.registry import JsonObject, ToolContext, register


def read_voice(_args: JsonObject, _context: ToolContext) -> str:
    style = your_voice.text()
    learned = your_voice.learned_at()
    if style is None or learned is None:
        return json.dumps({"message": "No writing style learned yet", "style": None})
    on = datetime.fromtimestamp(learned, UTC).date().isoformat()
    return json.dumps({"style": style, "learned_on": on}, ensure_ascii=False)


register(
    "GetUserVoice",
    {
        "description": (
            "Read how the user writes, learned from their sent mail and their edits to your "
            "drafts: greetings, sign-offs, length, tone, and phrases they use or avoid. Call it "
            "before writing words the user "
            "will send as themselves (emails, messages, replies, posts), then fit the style to "
            "where the words are going. Not for your own replies to the user. The user's request "
            "in this conversation beats their saved preferences, and both beat this learned "
            'style. Returns the style and the day it was learned, or "No writing style learned '
            "yet\" when there isn't one."
        ),
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    read_voice,
    namespace="atlas",
    step=("check", "how you write"),
    status="remembering",
)
