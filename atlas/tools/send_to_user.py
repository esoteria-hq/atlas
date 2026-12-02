"""SendToUser: the one way Atlas's words reach the user in a chat. Each call is a message; anything
else the model writes stays private (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
A cloud computer file it attaches is published as it is sent, so the message's card opens it; a
file on the user's Mac is looked for there as it is sent, and goes as the Mac spells its path
(`sent_mac_files`). A file Atlas made attaches by its id: one a helper of this chat's work made
is handed to the chat as it is sent, as Grok Bot's parent sends what its helpers made (issue
57). A widget is a question with options, sent last: it ends the turn, and the user's pick or
own words come as their next message
(docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md). Words that point at a
card no tool made are refused (`card_claims`). A file sent whose checks failed or couldn't run
goes out marked Unfinished, and the turn goes on until Atlas tells the user what is left. A text
message shows info cards by the ids tools gave in this chat's recent turns (`cards`,
`info_card_ids`; docs/adr/2026-11-07-info-cards-show-by-id.md)."""

import json
import re
from difflib import SequenceMatcher
from pathlib import PurePosixPath
from typing import cast

from atlas.document_models import Verification
from atlas.home_paths import in_home_folder
from atlas.integrations.cloud_computer import (
    CloudComputer,
    CloudComputerError,
    cloud_computer_configured,
)
from atlas.published_results import cloud_file_digest
from atlas.store import (
    coding_jobs,
    document_checks,
    document_sources,
    home_moves,
    published_files,
    tasks,
)
from atlas.store.question_steps import Question
from atlas.store.sessions import active_messages
from atlas.tool_names import current_call
from atlas.tools import card_claims, coding_job_mentions, info_card_ids, sent_mac_files
from atlas.tools.ask_user_question import ASKED, ONE_AT_A_TIME, asked_already
from atlas.tools.registry import (
    SEND_TO_USER,
    SENT_UNFINISHED,
    FinishedCall,
    InARun,
    JsonObject,
    ToolContext,
    concrete_call,
    dispatch,
    parse_arguments,
    register,
    tool_error,
)
from atlas.tools.sent_message import (
    JOBS_SHOWN,
    MAC_PATHS,
    MOST_JOBS,
    STORYBOARD_SENT,
    SentFile,
    ends_turn,
    read_sent,
)
from atlas.tools.toolsets import CODING_AGENT

_FILE = {
    "type": "string",
    "description": (
        "A file:// URL, such as file:///data/home/chats/Acme renewal/chart.png; the id of a "
        "file Atlas made (WriteDocument's file.id, yours or one a Subagent reported); or a file "
        "on the user's Mac by its path exactly as the tool that found it gave it (~/…)."
    ),
}

# Grok Bot's refusal (send-message-tool.ts AUDIO_ATTACHMENT_AFTER_VOICE_MEMO_ERROR): the memo is
# the turn's answer, never also an audio file.
AUDIO_AFTER_VOICE_MEMO = (
    "A voice memo already carries this answer; don't also send an audio file. Nothing was sent."
)
_AUDIO_SUFFIXES = frozenset(
    {".mp3", ".m4a", ".wav", ".aac", ".ogg", ".oga", ".opus", ".flac", ".aif", ".aiff", ".caf"}
)


_NO_CLOUD_FILES = (
    "this profile has no cloud computer, so no file:// file exists. Attach a file Atlas made "
    "(with WriteDocument, yours or a Subagent's) by its id instead."
)
# A published file's id (`published_files.publish`, uuid4 hex).
_FILE_ID = re.compile(r"^[0-9a-f]{32}$")
_NOT_THIS_WORK = (
    "that file was made in other work than this chat's. Attach a file you or a Subagent of this "
    "chat made."
)

SCHEMA: JsonObject = {
    "description": (
        'Send a message to the user. Follow "How a turn works" in your instructions for when to '
        'reply, update, and finish, and "Autonomy" and "Asking for decisions" before asking the '
        'user anything. Say "done" only once the end state is verified; otherwise name the '
        "actual state (drafted, sent, waiting, blocked). The final send delivers everything "
        "asked for, in the form asked: the result itself or a plain statement that it is "
        "unavailable, never a pointer to an earlier message or process notes. For an OS "
        "permission (a protected folder, screen recording, microphone, camera), just attempt "
        "the action and let the OS show its own dialog; don't announce it or invent a "
        "permission card. A cloud computer desktop step only the user can do (SSO, a passkey, "
        "2FA, a captcha the subagent could not get past, a payment confirmation, a login you "
        "can't fill) goes to the user through Take over (RequestTakeOver). "
        "Attach a file you made on the cloud computer by its file:// URL in the home folder "
        "(file:///data/home/…; it is published as it is sent), a file Atlas made (WriteDocument "
        "and the like, yours or one a Subagent reported) by its id, or a file on the user's Mac "
        "by the path a Mac tool returned, which the user opens on that Mac. A path a tool gave "
        "(a Mac tool, or a coding job's end or list_artifacts) goes exactly as given, ~/… "
        "included: never write ~ out as a folder or make it a file:// URL. Not for what you are "
        "doing now (SetStatus) or a message to anyone else (DraftExternalMessage). Returns that "
        "the message was sent, or why it wasn't (a file that couldn't be attached)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "type": {
                "type": "string",
                "enum": ["text", "attachment", "widget"],
                "description": (
                    "text (default); attachment: a file or standalone media; widget: a question "
                    "with options."
                ),
            },
            "content": {
                "type": "string",
                "description": (
                    "Required for type:text. Markdown with real newlines, not literal \\n."
                ),
            },
            "url": {
                **_FILE,
                "description": (
                    "Required for type:attachment. A file:// file, video, or image sent alone, "
                    "such as file:///data/home/chats/Acme renewal/report.pdf; the id of a file "
                    "Atlas made; or a file on the user's Mac by its path exactly as the tool "
                    "that found it gave it (~/…)."
                ),
            },
            "images": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "url": {**_FILE, "minLength": 1},
                        "alt": {
                            "type": "string",
                            "description": "Shown on hover and as the fullscreen caption.",
                        },
                    },
                    "required": ["url"],
                },
                "description": (
                    "type:text. Images shown in the same bubble, below the text; use "
                    "type:attachment only when an image is the whole message. Never embed "
                    "![](…) in content."
                ),
            },
            "alt": {
                "type": "string",
                "description": "type:attachment. Image description, shown on hover and fullscreen.",
            },
            "widget": {
                "type": "object",
                "properties": {
                    "prompt": {
                        "type": "string",
                        "minLength": 1,
                        "description": "The one question, in a natural sentence.",
                    },
                    "helpText": {
                        "type": "string",
                        "minLength": 1,
                        "description": "A short line under the question; usually left out.",
                    },
                    "options": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "label": {
                                    "type": "string",
                                    "minLength": 1,
                                    "description": "The option as the user taps it, one line.",
                                },
                                "value": {
                                    "type": "string",
                                    "minLength": 1,
                                    "description": (
                                        "Reply text returned when picked; defaults to label."
                                    ),
                                },
                                "description": {
                                    "type": "string",
                                    "minLength": 1,
                                    "description": "A line under the label; usually left out.",
                                },
                                "style": {
                                    "type": "string",
                                    "enum": ["default", "primary", "danger"],
                                    "description": "primary for the likely pick; danger for one "
                                    "that destroys something.",
                                },
                            },
                            "required": ["label"],
                        },
                        "minItems": 1,
                        "maxItems": 6,
                        "description": "1 to 6 options, each real and something Atlas can do.",
                    },
                    "multiSelect": {
                        "type": "boolean",
                        "description": "Allow several picks, returned one per line.",
                    },
                    "allowCustom": {"type": "boolean", "description": "Allow a typed answer."},
                    "dismissOnMoveOn": {
                        "type": "boolean",
                        "description": (
                            "Auto-dismiss once the user sends a newer message without answering."
                        ),
                    },
                },
                "required": ["prompt", "options"],
                "description": (
                    "Required for type:widget. A question with options; the picked value returns "
                    "as the user's reply."
                ),
            },
            "cards": {
                "type": "array",
                "items": {"type": "string", "minLength": 1, "maxLength": 32},
                "maxItems": 5,
                "description": (
                    "Optional, type:text. Card ids from this chat's tool results (an item's "
                    '"card"), at most 5; each shows as a card under your reply, in list order. '
                    "Keep content to a sentence or two on what matters: a send whose content "
                    "restates a card it lists (its line, its link, or three or more of the items' "
                    "names) is refused."
                ),
            },
            "coding_jobs": {
                "type": "array",
                "items": {"type": "string", "minLength": 1, "maxLength": 80},
                "maxItems": 10,
                "description": (
                    "Optional, type:text or attachment. Coding job ids (job_id from CodingAgent) "
                    "whose cards "
                    "show under your words: each card shows the job's state, branch, changes, "
                    "pull request and the files it saved, live, with Open for its work; several "
                    "group into one card of rows. List every job the message mentions, hands off "
                    "to or reports on, every time; the card never replaces your words, and you "
                    "call it the job, never a card."
                ),
            },
            "voice_memo": {
                "type": "boolean",
                "description": (
                    "type:text without images. Speaks content as a voice memo; follow the voice "
                    "memo rules in your instructions."
                ),
            },
            "end_turn": {
                "type": "boolean",
                "description": "True ends the turn once this send succeeds.",
            },
        },
    },
}


async def send_to_user(args: JsonObject, context: ToolContext) -> str:
    message = read_sent(args)
    if isinstance(message, str):
        return tool_error(message)
    if isinstance(message, Question):
        if asked_already(context):
            return tool_error(ONE_AT_A_TIME)
        return json.dumps({"message": ASKED, "turn": "ended"})
    if _is_audio(message.attachment) and voice_memo_sent(context):
        return tool_error(AUDIO_AFTER_VOICE_MEMO)
    if message.type == "text" and _repeats_this_turn(context, message.content):
        return tool_error(REPEATED)
    if (
        context.task is not None
        and card_claims.points_at_a_card(message.content)
        and card_claims.holds_the_turn(context.database, context.task)
    ):
        return tool_error(card_claims.CARD_SPEAKS_FOR_ITSELF)
    if message.cards:
        shown = info_card_ids.chosen(context, message.cards)
        if isinstance(shown, str):
            return tool_error(shown)
        if info_card_ids.restates(message.content, [card.card for card in shown]):
            return tool_error(info_card_ids.RESTATED)
    if (unknown := _not_this_chats_job(context, message.coding_jobs)) is not None:
        return tool_error(
            f"coding_jobs lists {unknown}, which this chat neither launched nor watches, so nothing"
            " was sent. List this chat's jobs with CodingAgent list; to show another chat's or a"
            " routine's job, watch it first."
        )
    # A voice memo is words alone, Grok Bot's way: it shows no card, listed or not.
    jobs = message.coding_jobs if message.voice_memo else _jobs_shown(context, message.coding_jobs)
    if refused := coding_job_mentions.job_words_refused(
        context.database, context.session_id, message.content, jobs
    ):
        return tool_error(refused)
    if (
        not message.cards
        and not jobs
        and card_claims.points_at_a_card(message.content)
        and not card_claims.card_in_the_chat(context.database, context.session_id)
    ):
        return tool_error(card_claims.NO_CARD_HERE)
    moved = home_moves.moved_folders(context.database)
    spelled: dict[str, str] = {}
    for file in message.files():
        if not _on_the_mac(file.path, moved):
            continue
        found = await sent_mac_files.looked_for(file.path, context)
        if isinstance(found, str):
            return tool_error(f"Couldn't attach {file.path}: {found} Nothing was sent.")
        if found.path != file.path:
            spelled[file.path] = found.path
    sent: list[str] = []
    for file in message.files():
        if _on_the_mac(file.path, moved):
            continue
        made = (
            published_files.find(context.database, file.path) if _FILE_ID.match(file.path) else None
        )
        if made is not None:
            got = _handed_over(made, context) or made
        else:
            got = await _published(file.path, context)
        if isinstance(got, str):
            return tool_error(f"Couldn't attach {file.path}: {got} Nothing was sent.")
        sent.append(got.id)
    # What it sent is finished; its work's other files were the way there (issue 76).
    published_files.mark_sent(context.database, sent, context.clock().timestamp())
    # A job's picture sent here is its card's tile now: the card goes out again with it.
    for job_id in jobs:
        coding_jobs.show_again(context.database, job_id)
    info_card_ids.show(context, message.cards)
    left = _checks_left(context, sent)
    # A one-shot, one-slide deck went to the user as its storyboard, its plan text standing for
    # the deck (PR #262's run): the send says what a storyboard is, and the turn goes on.
    plans = _storyboards(context, sent)
    named: JsonObject = {STORYBOARD_SENT: " ".join(plans)} if plans else {}
    if jobs:
        named[JOBS_SHOWN] = list(jobs)
    if spelled:
        named[MAC_PATHS] = dict(spelled)
    if not left:
        ended = {"turn": "ended"} if message.end_turn and not plans else {}
        return json.dumps({"sent": True, **named, **ended})
    # Its card says only "Unfinished": the turn goes on until a message says what is left
    # (`undelivered_reply.UNFINISHED_UNSAID`).
    return json.dumps(
        {
            "sent": True,
            **named,
            SENT_UNFINISHED: left,
            "message": "Sent, marked Unfinished: its checks didn't pass. "
            + " ".join(left)
            + " Your turn goes on until you tell the user each thing left, in plain words, and"
            " offer to fix it; never call it done or say its checks passed.",
        }
    )


def _storyboards(context: ToolContext, sent: list[str]) -> list[str]:
    """What each deck storyboard among the files just sent is: the plan of the deck, not the
    deck (`DocumentSpec.storyboard`, kept with the file's source)."""
    said: list[str] = []
    for file_id in sent:
        source = document_sources.of(context.database, file_id)
        if not (source and source.get("storyboard")):
            continue
        file = published_files.find(context.database, file_id)
        said.append(
            f"{file.name if file else file_id} is the deck's storyboard: its plan, each slide's "
            "layout with a line for what goes in each placeholder, not the deck. Say so, and ask "
            "whether the plan works; for one shot, brief the build next. Never call it the deck "
            "or done."
        )
    return said


def _checks_left(context: ToolContext, sent: list[str]) -> list[str]:
    """What the user still has to hear of the files just sent whose checks failed or couldn't run,
    whose card says only "Unfinished": a deck went out with an empty header band and not a word
    on it (PR #262's run). Empty when every one passed."""
    said: list[str] = []
    for file_id in sent:
        stored = document_checks.read(context.database, file_id)
        checks = Verification.model_validate_json(stored) if stored else None
        if checks is None or checks.outcome == "passed":
            continue
        file = published_files.find(context.database, file_id)
        why = " ".join(checks.warnings) or "No reason was given."
        said.append(f"{file.name if file else file_id}: {why}")
    return said


def _is_audio(file: SentFile | None) -> bool:
    return file is not None and PurePosixPath(file.path).suffix.lower() in _AUDIO_SUFFIXES


def voice_memo_sent(context: ToolContext) -> bool:
    """Whether a voice memo went to the user earlier in this turn: a SendToUser with voice_memo
    that worked, since the user's last message."""
    return any(_is_memo(*call) for call in _sent_this_turn(context))


def _sent_this_turn(context: ToolContext) -> list[tuple[str, str]]:
    """Each SendToUser that worked since the user's last message, as its name and arguments."""
    messages = active_messages(context.database, context.session_id)
    users = [index for index, message in enumerate(messages) if message.role == "user"]
    turn = messages[users[-1] + 1 :] if users else messages
    sent = {m.tool_call_id for m in turn if m.role == "tool" and '"sent": true' in m.content}
    return [
        (call.name, call.arguments)
        for message in turn
        for call in message.tool_calls
        if call.call_id in sent
    ]


# A message this many words or longer that is this alike to one sent this turn repeats it: the
# deck's outline went twice in one turn, a few words changed (PR #262's third run). A short
# update ("Still working on slide 4.") may look like the one before it and still be news.
_REPEAT_WORDS = 30
_REPEAT_ALIKE = 0.8
REPEATED = (
    "This repeats a message you already sent this turn, nearly word for word. Nothing was sent: "
    "send only what is new, or nothing."
)


def _repeats_this_turn(context: ToolContext, content: str) -> bool:
    """Whether `content` repeats a message sent this turn: the same words at any length (a short
    update went twice in one deck run, 2026-11-10), or nearly the same words at `_REPEAT_WORDS`
    or more."""
    words = content.split()
    same = _words_alone(content)
    for name, arguments in _sent_this_turn(context):
        name, arguments = current_call(name, arguments)
        if name != SEND_TO_USER:
            continue
        sent_before = str((parse_arguments(arguments) or {}).get("content", ""))
        if same and _words_alone(sent_before) == same:
            return True
        if len(words) >= _REPEAT_WORDS and (
            SequenceMatcher(None, sent_before.split(), words, autojunk=False).ratio()
            >= _REPEAT_ALIKE
        ):
            return True
    return False


def _words_alone(text: str) -> list[str]:
    """`text`'s words, in lower case, without punctuation or dashes."""
    return re.findall(r"[\w']+", text.lower())


def _is_memo(name: str, arguments: str) -> bool:
    name, arguments = current_call(name, arguments)
    return name == SEND_TO_USER and (parse_arguments(arguments) or {}).get("voice_memo") is True


def _jobs_shown(context: ToolContext, listed: tuple[str, ...]) -> tuple[str, ...]:
    """The coding jobs whose cards the send shows: those it `listed`, then each a CodingAgent call
    of its own model step names by `job_id`, then each its turn worked on
    (`coding_job_mentions.jobs_worked_on`), decided by the calls and never by the words. A launch
    beside it names no job until it returns, so an "On it" sent beside one shows none."""
    beside = [
        job_id
        for job_id in _named_beside(context)
        if _not_this_chats_job(context, (job_id,)) is None
    ]
    worked_on = coding_job_mentions.jobs_worked_on(context.database, context.session_id)
    return tuple(dict.fromkeys((*listed, *beside, *worked_on)))[:MOST_JOBS]


def _named_beside(context: ToolContext) -> list[str]:
    """The job each CodingAgent call in the same model step as this call names by `job_id`."""
    step = next(
        (
            message
            for message in reversed(active_messages(context.database, context.session_id))
            if any(call.call_id == context.tool_call_id for call in message.tool_calls)
        ),
        None,
    )
    named: list[str] = []
    for call in step.tool_calls if step else ():
        name, arguments = concrete_call(call.name, call.arguments)
        job_id = (parse_arguments(arguments) or {}).get("job_id") if name == CODING_AGENT else None
        if isinstance(job_id, str) and job_id.strip():
            named.append(job_id.strip())
    return named


def _not_this_chats_job(context: ToolContext, job_ids: tuple[str, ...]) -> str | None:
    """The first of `job_ids` whose card this chat can't show: no job of the user's, deleted, or
    one this chat neither launched (nor its routine) nor watches."""
    for job_id in job_ids:
        if coding_jobs.launched_here(context.database, job_id, context.session_id) is not None:
            continue
        job = coding_jobs.find(context.database, job_id)
        watched = coding_jobs.watching(context.database, job_id, context.session_id)
        if job is None or job.deleted_at is not None or watched is None:
            return job_id
    return None


def _on_the_mac(path: str, moved: frozenset[str]) -> bool:
    """A path on the user's Mac as Atlas's Mac tools spell it, as `media_lines.is_mac_path` and the
    desktop's file cards decide: a `~/` path outside the home folder's own folders, or a volume."""
    return (path.startswith("~/") and not in_home_folder(path, moved)) or path.startswith(
        ("/Volumes/", "/Users/")
    )


def _handed_over(file: published_files.PublishedFile, context: ToolContext) -> str | None:
    """Hand a file Atlas made in this chat's work to the chat: a helper's file becomes the chat's,
    shown in this reply; why it can't be, else None. A file already the chat's, such as one sent
    in an earlier turn, goes again as it is."""
    task = context.task
    if task is None:
        return "there is no task here to attach it for."
    if file.session_id == task.session_id:
        return None
    made_by = tasks.find(context.database, file.task_id)
    family = tasks.root(context.database, task).id
    if made_by is None or tasks.root(context.database, made_by).id != family:
        return _NOT_THIS_WORK
    published_files.hand_over(
        context.database, file.id, task_id=task.id, session_id=task.session_id
    )
    return None


async def _published(path: str, context: ToolContext) -> published_files.PublishedFile | str:
    """Publish the cloud computer file `path` for this task as it is now: the version sent, or
    why it couldn't be. A version this task published that is still the file goes again; a file
    changed since is published anew, as Grok Bot reads the file at each send
    (~/code/grok-re/system-prompt/source-ce1748b/grok-bot-harness/src/runner/tools/
    send-message-tool.ts:138-158): a file rewritten and sent again in one turn went out as its
    first version."""
    task = context.task
    if task is None:
        return "there is no task here to publish it for."
    if context.cloud_computer is None or not cloud_computer_configured():
        return _NO_CLOUD_FILES
    earlier = _published_here(path, context)
    if earlier is not None and await _still_the_file(earlier, path, context):
        return earlier
    outcome = await dispatch(
        "PublishFile", json.dumps({"path": path}), context, offered=("PublishFile",)
    )
    result = parse_arguments(outcome.output) or {}
    made = result.get("file")
    if outcome.ok and isinstance(made, dict):
        published = published_files.find(context.database, str(cast(JsonObject, made).get("id")))
        if published is not None:
            return published
    return str(result.get("error") or result.get("message") or "it couldn't be published.")


async def _still_the_file(
    earlier: published_files.PublishedFile, path: str, context: ToolContext
) -> bool:
    """Whether the cloud computer file `path` is still what `earlier` published; False when it
    can't be read, so publishing it says why."""
    task = context.task
    if task is None:
        return False
    try:
        digest = await cloud_file_digest(
            context.database,
            cast(CloudComputer, context.cloud_computer),
            task,
            path,
            context.clock().timestamp(),
        )
    except (CloudComputerError, OSError, ValueError):
        return False
    return digest == earlier.digest


def _published_here(path: str, context: ToolContext) -> published_files.PublishedFile | None:
    """The file this task published from the cloud computer path `path`, if it has."""
    task = context.task
    if task is None:
        return None
    return next(
        (
            file
            for file in published_files.list_files(context.database, session_id=task.session_id)
            if file.task_id == task.id
            and file.source_path
            and published_files.normal_path(file.source_path) == path
        ),
        None,
    )


def _ends_turn(call: FinishedCall) -> bool:
    return call.ok and ends_turn(call.args, call.result)


register(
    SEND_TO_USER,
    SCHEMA,
    send_to_user,
    ends_run=_ends_turn,
    namespace="atlas",
    step=("write", "you a message"),
    status="speaking",
    # A widget asks the user; a message with end_turn waits on nothing.
    waits_on=lambda args: "answer" if args.get("type") == "widget" else None,
    in_a_run=InARun(speaks=True),
)
