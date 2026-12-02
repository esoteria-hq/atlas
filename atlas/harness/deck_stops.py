"""The `slides` skill's storyboard stop, held in code for the user's chat: a new deck's `build`,
`fix` or `finish` brief starts a Subagent only once the user answered the storyboard the chat sent
them, or when the brief quotes the user's own words asking for one shot. Told "go ahead, your own
style" (an answer to the template question), the chat briefed its builder "do NOT stop for
template or storyboard approval" (PR #262's third run, 1 of 2)."""

import json
import re
from collections.abc import Sequence
from typing import cast

from atlas.store.sessions import Message
from atlas.tools.registry import SEND_TO_USER, concrete_call

# How a brief names its workflow and phase, by label (the skill's "The brief": "workflow:
# new-plain", "Phase: build"), and quotes the user's words asking for one shot. The colon keeps a
# word after "phase" in a sentence from reading as its label: "follow it for this phase. Build
# with WriteDocument" refused a storyboard brief as a build (live run, 2026-11-10).
_WORKFLOW = re.compile(r"\bworkflow\s*:\s*(new-plain|new-template|edit)\b", re.IGNORECASE)
_PHASE = re.compile(r"\bphase\s*:\s*(family|storyboard|build|fix|finish)\b", re.IGNORECASE)
_ONE_SHOT = re.compile(r"\bone shot\b\W{0,4}[\"“](.+?)[\"”]", re.IGNORECASE)
_NEW = frozenset({"new-plain", "new-template"})
_PAST_THE_STORYBOARD = frozenset({"build", "fix", "finish"})

UNAPPROVED = (
    "Not started: this brief builds a new deck past its storyboard, and the user hasn't answered "
    "the storyboard yet. Start the storyboard Task (phase: storyboard), send its deck with its "
    "lines, ask whether the plan works, and end your turn; brief the build once they answer. An "
    'answer to an earlier stop, such as "your own style" or "the light one", is not one shot. '
    'Only when the user\'s own words asked for one shot ("just make it", "don\'t ask"), put '
    'them in the brief, word for word: one shot: "<their words>".'
)


def unapproved_build(prompt: str, history: Sequence[Message]) -> str | None:
    """Why the brief `prompt` can't start in a chat whose active messages are `history`
    (`UNAPPROVED`); None for a brief with no storyboard stop before it, one sent after the user
    answered the newest storyboard, or one quoting the user's words asking for one shot."""
    workflow = _WORKFLOW.search(prompt)
    phase = _PHASE.search(prompt)
    if not workflow or not phase:
        return None
    if workflow[1].lower() not in _NEW or phase[1].lower() not in _PAST_THE_STORYBOARD:
        return None
    if _storyboard_answered(history) or _one_shot_asked(prompt, history):
        return None
    return UNAPPROVED


def _storyboard_answered(history: Sequence[Message]) -> bool:
    """Whether, after the chat's newest storyboard brief, a message reached the user and the
    user answered it in their own words."""
    briefed = sent = False
    for message in history:
        if message.role == "user" and _the_users(message):
            if briefed and sent:
                return True
            continue
        for call in message.tool_calls:
            name, arguments = concrete_call(call.name, call.arguments)
            if name == "Task" and _phase_of(arguments) == "storyboard":
                briefed, sent = True, False
            elif name == SEND_TO_USER:
                sent = sent or briefed
    return False


def _the_users(message: Message) -> bool:
    """A message the user wrote or picked, not Atlas's own words (a Subagent's report, a wake)."""
    return not message.summary and not message.display_metadata.from_atlas


def _phase_of(arguments: str) -> str:
    try:
        brief: object = json.loads(arguments or "{}")
    except ValueError:
        return ""
    prompt = cast(dict[str, object], brief).get("prompt") if isinstance(brief, dict) else None
    found = _PHASE.search(prompt) if isinstance(prompt, str) else None
    return found[1].lower() if found else ""


def _one_shot_asked(prompt: str, history: Sequence[Message]) -> bool:
    """Whether the brief quotes, as its one shot, words the user wrote in this chat."""
    quoted = _ONE_SHOT.search(prompt)
    words = _even(quoted[1]) if quoted else ""
    return len(words) >= 3 and any(
        words in _even(message.content)
        for message in history
        if message.role == "user" and _the_users(message)
    )


def _even(text: str) -> str:
    return " ".join(text.replace("’", "'").lower().split())
