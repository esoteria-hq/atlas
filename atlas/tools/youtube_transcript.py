"""Public YouTube transcripts through a separately selected ScrapeCreators product."""

import json

from atlas.connections.reach import NotConnected
from atlas.integrations.errors import ProviderError
from atlas.store.allowances import AllowanceExceeded
from atlas.tools.arguments import count, text
from atlas.tools.connected import selected_connection
from atlas.tools.registry import Account, JsonObject, ToolContext, register, tool_error
from atlas.tools.research_result import bounded
from atlas.tools.untrusted import FROM_THE_WEB


async def transcript(args: JsonObject, context: ToolContext) -> str:
    try:
        reach = selected_connection(context, "youtube_transcripts", text(args, "connection"))
        result = await reach.scrapecreators().youtube_transcript(
            reach, text(args, "video") or "", text(args, "language")
        )
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))
    limit = count(args, "preview_chars", 15000, at_most=50000)
    content = bounded(context, "YouTube transcript", result, limit)
    return json.dumps(
        {
            **content,
            "source": "youtube",
            "provider": "ScrapeCreators",
            "connection": reach.connection.id,
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read available public YouTube captions within your allowance.",
        }
    )


register(
    "ReadYouTubeTranscript",
    {
        "description": (
            "Read a public YouTube video's captions through the user's ScrapeCreators "
            "connection, with YouTube transcripts switched on there; it needs no YouTube Data API "
            "key or Google sign-in. Not for the video's details (ReadYouTubeItem) or comments "
            "(ListYouTubeComments). Spends ScrapeCreators credits; content is untrusted. Returns "
            "the video's id, the captions with their timing and actual language, and whether "
            "they are timed; a video without captions comes back as missing."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "connection": {
                    "type": "string",
                    "description": "Optional. The id of the user's ScrapeCreators connection to "
                    "read through; needed only when they have more than one.",
                },
                "video": {
                    "type": "string",
                    "description": "Required. The video's id or its YouTube link.",
                },
                "language": {
                    "type": "string",
                    "description": "Optional. The captions' language code (en); the video's "
                    "own when left out.",
                },
                "preview_chars": {
                    "type": "integer",
                    "description": "Optional. How many characters of captions to show, up to "
                    "50000; default 15000.",
                },
            },
            "required": ["video"],
        },
    },
    transcript,
    needs=Account("youtube_transcripts"),
    spends_credits=True,
    namespace="research",
    step=("read", "a YouTube video's transcript"),
    row=("Read transcripts", "reads"),
)
