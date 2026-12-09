"""A chat session over /ws: the ping, the session itself, its history and its prompts."""

from atlas.api.contracts.connection import PingParams, PingResult
from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.replay import SessionEventsSinceParams, SessionEventsSinceResult
from atlas.api.contracts.request_keys import RequestStatusParams, RequestStatusResult
from atlas.api.contracts.sessions import (
    PromptStatusParams,
    PromptStatusResult,
    PromptSubmitParams,
    PromptSubmitResult,
    SessionCreateParams,
    SessionCreateResult,
    SessionInterruptParams,
    SessionInterruptResult,
    SessionResumeParams,
    SessionResumeResult,
)
from atlas.api.contracts.stored_sessions import (
    SessionDeleteParams,
    SessionDeleteResult,
    SessionHistoryParams,
    SessionHistoryResult,
    SessionListParams,
    SessionListResult,
    SessionRenameParams,
    SessionRenameResult,
    SessionSearchParams,
    SessionSearchResult,
    SessionSetAreaParams,
    SessionSetAreaResult,
)

PING = MethodContract(
    "ping",
    PingParams,
    PingResult,
    "Answered at once, even mid-run: the desktop's heartbeat.",
)
SESSION_CREATE = MethodContract(
    "session.create",
    SessionCreateParams,
    SessionCreateResult,
    "Start a session and attach this client to it. Nothing is stored until its first message."
    " Under a request key, the chat that key names: the same chat each time, after a restart too.",
)
SESSION_RESUME = MethodContract(
    "session.resume",
    SessionResumeParams,
    SessionResumeResult,
    "Attach this client to a stored chat session, live or not, so it receives the session's"
    " events and can submit to it; returns the run going now, if any, as of the session's"
    " latest event.",
)
SESSION_EVENTS_SINCE = MethodContract(
    "session.events.since",
    SessionEventsSinceParams,
    SessionEventsSinceResult,
    "After a reconnect: attach this client to the session again and return the events it"
    " missed, or say it must reload the session because they can't be replayed exactly.",
)
PROMPT_SUBMIT = MethodContract(
    "prompt.submit",
    PromptSubmitParams,
    PromptSubmitResult,
    "Send the user's message; the answer names its stored id, then the run's events follow."
    " Sent while a run is going, it is a correction the same run takes in (redirected: the"
    " model call in flight was stuck without a word from the model and was cut short for it;"
    " steered: it waited for the model call, compression or tool going to finish), answered"
    " once stored, before its message.correction; refused (session"
    " busy) when the run is stopping or ends first. Edit and regenerate name the user message"
    " it replaces, which with every message after it leaves the conversation; refused while"
    " a run is going (session busy), and when the message named isn't one of the user's in"
    " the session (invalid params). Sent with a client_message_id that already landed, nothing"
    " runs again and the answer is the first one.",
)
PROMPT_STATUS = MethodContract(
    "prompt.status",
    PromptStatusParams,
    PromptStatusResult,
    "After a dropped connection: did the message sent under this client_message_id land?"
    " Answered once it has landed or never will (a correction still waiting for its run is"
    " waited for); a session the engine never stored has received nothing.",
)
REQUEST_STATUS = MethodContract(
    "request.status",
    RequestStatusParams,
    RequestStatusResult,
    "After a dropped connection: did the request sent under this request key land? Answered"
    " once it has its answer or never will (one still running is waited for): done, it ran and"
    " answered with a result; refused, it was answered with a refusal; unknown, accepted but cut"
    " off by a restart, so it may have happened and is never run again; or not_received, and"
    " nothing of it will run.",
)
SESSION_INTERRUPT = MethodContract(
    "session.interrupt",
    SessionInterruptParams,
    SessionInterruptResult,
    "Stop the run going in the session: what Atlas wrote so far stays, marked interrupted,"
    " and the run's message.complete (status interrupted) follows the answer. A session with"
    " no run going answers not_running and nothing changes.",
)
SESSION_LIST = MethodContract(
    "session.list",
    SessionListParams,
    SessionListResult,
    "The user's chat sessions, most recently active first. A session is listed once its first"
    " message is stored.",
)
SESSION_HISTORY = MethodContract(
    "session.history",
    SessionHistoryParams,
    SessionHistoryResult,
    "One stored session's conversation as the user sees it, in order.",
)
SESSION_RENAME = MethodContract(
    "session.rename",
    SessionRenameParams,
    SessionRenameResult,
    "Give a stored chat session the user's own title, which no automatic title replaces. Every"
    " client gets session.title after the answer.",
)
SESSION_SET_AREA = MethodContract(
    "session.set_area",
    SessionSetAreaParams,
    SessionSetAreaResult,
    "Move a stored chat session to a work area chosen by the user, or clear its area (null).",
)
SESSION_SEARCH = MethodContract(
    "session.search",
    SessionSearchParams,
    SessionSearchResult,
    "The user's chat sessions with a message holding every word of the query (each word as a"
    " prefix), best match first, each with a snippet of its best match.",
)
SESSION_DELETE = MethodContract(
    "session.delete",
    SessionDeleteParams,
    SessionDeleteResult,
    "Delete a stored chat session with all its messages; its recorded usage stays. Refused"
    " with SESSION_BUSY while a run is going.",
)

SESSION_METHODS = (
    PING,
    SESSION_CREATE,
    SESSION_RESUME,
    SESSION_EVENTS_SINCE,
    PROMPT_SUBMIT,
    PROMPT_STATUS,
    REQUEST_STATUS,
    SESSION_INTERRUPT,
    SESSION_LIST,
    SESSION_HISTORY,
    SESSION_RENAME,
    SESSION_SET_AREA,
    SESSION_SEARCH,
    SESSION_DELETE,
)
