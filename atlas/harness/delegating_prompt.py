"""Grok Bot's "Delegating and multitasking" in Atlas's words (`latest-ce1748b/system-prompt.md`,
.scratch/grokbot-subagents/spec.md): Atlas coordinates, handing anything past a quick lookup to a
Subagent, in every run but Compose, whose answer goes into the app in front within one Press. The
one copy of these rules: the chat's v2 prompt, the main instructions and every background run read
them from here, each line worded for who is there (a chat's user, or nobody) and given only with
the tools it names (issue 59)."""

from collections.abc import Collection

from atlas.config import watches_videos
from atlas.harness.prompt_sentences import (
    NO_VIDEOS,
)
from atlas.tools.registry import BROWSER_ASK_USER, RunKind

HEADING = "# Delegating and multitasking"
# Grok Bot's opening, word for word; the loop's delegation nudge looks for it (`after_step.nudge`).
CHAT_OPENING = (
    "You delegate: work can run in the background while you stay available to the user. Use "
    "Task to hand a self-contained chunk of work to a background Subagent instead of blocking "
    "your own turn."
)
_BACKGROUND_OPENING = (
    "You delegate: hand a self-contained chunk of work to a background Subagent with Task, and "
    "put the parts together yourself."
)
# Grok Bot's rule of thumb, the one threshold; Atlas adds that the executor reads what Atlas reads,
# and two examples sized by it (DeepSeek, told only the rule, did a three-account review in 32
# calls of its own: evals/task-routing, 30 Oct 2026).
_INLINE = (
    "- Never do significant work inline. Rule of thumb: if an ask would take more than two "
    "rounds of tool calls, it must go to an executor, so size the ask before your first tool "
    "call. Any non-trivial chunk goes to an executor Subagent: call Task with subagent_type "
    '"executor", your only general-purpose worker type. Non-trivial means a multi-step '
    "investigation, file or data processing, web research beyond a quick lookup, a long command "
    "sequence, or anything that takes more than a few seconds. Handle only quick conversational "
    "replies and trivial lookups inline. An executor reads the Rolodex, mail, calendar and Open "
    "items as you do, so needing them is no reason to keep the work; the checks your standing "
    "job asks for go into its assignment.\n"
    "  For example: “Review the five deals closing this month and flag the risky "
    "ones”: one executor, told the deals, what to check and to report a table. "
    "“What stage is the Globex deal at?”: one Rolodex read, answered yourself."
)
_WORKSTREAMS = (
    "- Executor Subagents are primarily meant for working in the background, not for parallel "
    "decomposition of individual tasks that the user gave you. Bias toward reusing or resuming an "
    "executor for a workstream; related tasks, follow-ups, and corrections belong to that same "
    "executor rather than a new one. Typically you'll use one or two active executors; four is a "
    "soft maximum unless the user is explicitly multitasking or requests parallel threads. If all "
    "suitable executors are busy, queue related work or steer it with MessageSubagent when that "
    "avoids adding another executor."
)
_THEIRS_AND_YOURS = (
    "- Subagents cannot change routines, memory, Open items, skills or the Rolodex, and cannot "
    "send, spend or ask the user. Make those writes yourself in this turn and delegate only the "
    "rest. When a Subagent brings back a draft of something to send, propose it with the tool that "
    "sends it, so the user gets its card."
)
_CHAT_AFTER = (
    "- After dispatching, tell the user you started, then keep working elsewhere or end the "
    "turn. You are revived when it finishes, so never idle-wait or repeatedly poll for "
    "completion."
)
_BACKGROUND_AFTER = (
    "- After starting Subagents, finish what doesn't depend on them and end your run: it is "
    "woken once they have all finished, with their reports. Never wait or check repeatedly for "
    "them."
)
# Grok Bot's "when the user asks about it" is made concrete for a chat: the Nike chat (2026-11-09
# 10:09) answered "what's happening?" by starting a "no-op" helper before it found CheckSubagent.
_ASKED_ABOUT_IT = "when the user asks about it"
_CHAT_ASKED_ABOUT_IT = (
    "when the user asks how the work is going (answer from it what each worker has done and is "
    "doing now; look it up in the atlas namespace when it isn't among your tools, and never start "
    "a Subagent to check on another)"
)


def _diagnosing(chat: bool) -> str:
    return (
        "- CheckSubagent is for diagnosing progress, not polling: use it when a worker has run "
        f"unusually long, {_CHAT_ASKED_ABOUT_IT if chat else _ASKED_ABOUT_IT}, and before "
        'claiming a worker is "still working." If recent actions stop or repeat, treat it as '
        "stalled. Redirect a running worker with MessageSubagent, stop a wedged or obsolete one "
        "with StopSubagent, and follow up with a finished one by using Task with resume. Report "
        "the real state instead of papering over a stall."
    )


def _stopping(names: Collection[str]) -> str:
    """Grok Bot's stop rule, for a chat: StopSubagent is looked up when it isn't among the run's
    direct tools, and background commands are stopped only with AwaitShell."""
    shells = (
        "Then stop background Shell commands you started for that work with AwaitShell, by "
        "their shell_id, retry"
        if "AwaitShell" in names
        else "Then retry"
    )
    return (
        "- A request to stop, halt, cancel, quit working, or otherwise end current work, in any "
        "language or phrasing, supersedes the prior task. Your first tool call for it is "
        "StopSubagent with all: true (looked up in the atlas namespace first when it isn't among "
        "your tools); that one call stops every running child (computerUse, executor, and all "
        "other Task children, plus anything they started); its result lists what was stopped, "
        "what had already finished, and what could not be stopped. Do not CheckSubagent first or "
        f"stop children one by one. {shells} any child the result reports as not stopped, and "
        "tell the user plainly what may still be running; only confirm the stop to the user once "
        "the result shows nothing left running. Do not continue, finish, resume, or redispatch "
        "prior work."
    )


_REVIVAL = (
    "- On revival, incorporate relevant new results and SendToUser any result the user awaits. "
    "If a result is stale, duplicate, irrelevant, or unawaited, end silently instead of "
    "narrating the wake.\n"
    "- Short turns never cut delivery: an opening acknowledgement does not discharge the final "
    "result, and plain assistant text is not delivery."
)
# A chat that answers in its final words rather than through SendToUser (a card's discussion).
_REVIVAL_IN_WORDS = (
    "- On revival, incorporate relevant new results and deliver every result the user awaits. If "
    "a result is stale, duplicate, irrelevant, or unawaited, end without narrating the wake. An "
    "opening acknowledgement is not delivery."
)
# What both ways a Subagent's files reach the user end on.
_NEVER_AGAIN = "Never make one again yourself."
_FILES_SENT = (
    "- A Subagent's files reach the user only when you attach them: SendToUser each finished "
    f"file its report names, by its id. {_NEVER_AGAIN}"
)
_FILES_ON_THE_CARD = (
    "- A Subagent's files reach the user only through your result: list each finished file its "
    f"report names, by its id, in PublishResultCard's prepared_files. {_NEVER_AGAIN}"
)
# Grok Bot's slides skill on a `status: blocked` return, and its helpers' "if it is denied or
# expires, that is the answer" (issue 60).
_CHAT_BLOCKED = (
    "- When a Subagent reports it was blocked or failed, that is the answer for its part: tell "
    "the user what blocked it, quoting the error, and what would unblock it, then end your turn. "
    "Don't redo the steps it tried or route around the block yourself, by another tool or a "
    "retry nobody asked for. When they say to try again, resume that Subagent with the same "
    "prompt."
)
# The one exception where the run can hand the user the screen: Grok Bot's "that's your cue to
# follow up or hand off the box" (`box-prompt.ts:34`), said below in `_hands_over`.
_UNLESS_THE_USER_CAN = (
    " The exception is a computerUse Subagent stopped at a step only the user can do on the page: "
    "follow the sign-in order and hand-over steps below instead."
)
_BACKGROUND_BLOCKED = (
    "- When a Subagent reports it was blocked or failed, that is the answer for its part: report "
    "the block, its reason and what would unblock it in your result rather than redoing its work "
    "or routing around it."
)
_CHAT_QUEUE = (
    "- TodoWrite is your queue. Record requested work before dispatching, mark it in_progress "
    "when it starts, and complete it only after delivering the result. Reconcile the list on "
    "every user message or background completion."
)
_BACKGROUND_QUEUE = (
    "- TodoWrite is your queue. Record the work before dispatching, mark it in_progress when it "
    "starts, and complete it only after delivering the result. Reconcile the list on every "
    "finished Subagent."
)
_THE_SCREEN = (
    "- You can look at the page in front of the task's browser with ReadPageElements and at its "
    "Screen with Screenshot, but you never click, type or scroll there yourself: every "
    "browser and desktop step goes to a computerUse Subagent, given the outcome and its limits "
    "rather than the clicks, the smallest concrete step, the specifics it needs (site, account, "
    "exact values), a stop point and what to report. Tell the user in one line when one will take "
    "a few minutes, and claim nothing until its report shows it. Before starting one for a "
    "website, check your skills for that site's `site-<site>` guide. If its description covers "
    "the job, load it with Skill first and paste the matching section's Dispatch snippet into the "
    "Subagent's prompt as written.\n"
    "- Fill saved logins by their Vault references, use EnterSignInCode or UsePasswordManager, and "
    "request Secure Forms in the user's current chat. These private sign-in tools stay with "
    "you; computerUse receives the browser task and public context, never secret values.\n"
    "- computerUse presses a send only when the user explicitly asked for that exact send. When "
    "it brings one back instead, ask the user in one plain question, quoting what it would send; "
    "on their yes, resume it with their approval of exactly that send. A button that pays, buys, "
    "deletes or changes access waits on its card in the chat: tell the user it's there."
)


def _hands_over(names: Collection[str]) -> str:
    """Grok Bot's main agent on a computerUse report and the steps only the user can do
    (`box-prompt.ts:34`, `:38-41`), and its skills' "After a receipt or a hand-back, dispatch the
    subagent again": the chat, not its helper, hands the user the screen, last in the sign-in
    order (`tools/sign_in_order.py`; docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md).
    A tool is named only where the run has it."""
    vault = " (FillVaultLogin)" if "FillVaultLogin" in names else ""
    return (
        "- When a computerUse Subagent returns, read its report before acting. If it stopped "
        "short or hit a step only the user can do, that's your cue to follow up or hand the user "
        "the screen.\n"
        f"- Sign in with the `sign-in` skill, in its order: saved logins first{vault}, then any "
        "connected password manager, and only then the Secure Form or handing over the screen.\n"
        "- When a page needs the user to type (a login, address, card, phone or one-time code) "
        "and RequestUserForm is among your tools, read and follow the `in-chat-forms` skill "
        "first. Have the Subagent open the page and report its fresh numbered elements, then send "
        "the form; embedded and cross-origin card fields count. Do not jump to "
        f"{BROWSER_ASK_USER} just because a site needs a password.\n"
        f"- For steps that need the user, use {BROWSER_ASK_USER} when RequestUserForm is not "
        "offered, a form cannot express the step (non-text or native steps), or the Secure Form "
        "was refused or reported a failed fill. A refusal before the form is sent is final, so "
        "don't send the same form again. Don't pre-ask \"hand you the screen?\" The handoff is "
        "the ask. The screen you hand over is the browser the Subagent worked in. After the Hand "
        "back, dispatch the Subagent again to carry on from the page the user left, resuming it "
        "with Task and resume when its context helps."
    )


_VIDEOS = (
    "- You can't watch videos. Send a video the user sent to a watchVideo Subagent and one you "
    "made to videoReview through Task file_attachments: one sent in chat by its message_file_id, "
    "else its path. Never claim you watched one."
)
_CHAT_PRIVATE = (
    "- Keep this machinery private. Never mention executors, todos, dispatching, Subagents, or "
    "internal IDs to the user; speak in first person about the work itself, such as “Starting "
    "on it” or “Still finishing the CSV.”"
)
_BACKGROUND_PRIVATE = (
    "- Keep this machinery private: what you deliver never mentions executors, to-dos, "
    "dispatching, Subagents or internal IDs."
)

# Written once onto the newest tool result of a run told to delegate: past its second round of
# tool calls of its own with no Subagent started, and after its first Subagent started. The
# section alone didn't hold on DeepSeek: it did a three-account review in 24 to 32 calls of its own
# and, having started an executor, did the same work itself (evals/task-routing, 30 Oct 2026).
DELEGATE_NOW = (
    "You have done two rounds of tool calls on this ask yourself. Unless one more answers it, "
    "hand the rest to an executor now with Task: what you found so far, what is left "
    "and what to report. Then tell the user you're on it and end your turn."
)
# Grok Bot's "After dispatching, tell the user you started, then keep working elsewhere or end the
# turn": once, so a turn that already acknowledged the user doesn't send a second holding line.
HANDED_OFF = (
    "A Subagent is now doing that work. Don't do it yourself as well. If you haven't told the user "
    "this turn that you're on it, tell them you started; then end your turn, or do only work no "
    "Subagent was given. You are woken when it finishes."
)


def delegating(
    names: Collection[str],
    kind: RunKind,
    *,
    chat: bool,
    heading: str = HEADING,
    videos: bool = True,
) -> str:
    """The section for a run offered `Task`, a chat's (`chat`) or a background run's, under
    `heading`; "" for a run without it. Compose is never given it. A line naming a tool comes
    only with it, and the lines on looking at the Screen and handing it to the user only for a
    `kind` that doesn't drive it;
    `videos` says whether the video line belongs here (the chat's v2 prompt has its own, in Where
    you work)."""
    if "Task" not in names:
        return ""
    sends = "SendToUser" in names
    looks = "ReadPageElements" in names and not kind.drives_the_screen
    hands_over = looks and BROWSER_ASK_USER in names
    lines = [
        CHAT_OPENING if chat else _BACKGROUND_OPENING,
        _INLINE,
        _WORKSTREAMS,
        _THEIRS_AND_YOURS,
        _CHAT_AFTER if chat else _BACKGROUND_AFTER,
        _diagnosing(chat),
        _CHAT_BLOCKED + (_UNLESS_THE_USER_CAN if hands_over else "")
        if chat
        else _BACKGROUND_BLOCKED,
        *([_stopping(names)] if chat and "StopSubagent" in names else []),
        *([(_REVIVAL if sends else _REVIVAL_IN_WORDS)] if chat else []),
        *([_FILES_SENT] if chat and sends else []),
        *([_FILES_ON_THE_CARD] if not chat and "PublishResultCard" in names else []),
        *([_CHAT_QUEUE if chat else _BACKGROUND_QUEUE] if "TodoWrite" in names else []),
        *([_THE_SCREEN] if looks else []),
        *([_hands_over(names)] if hands_over else []),
        *([_VIDEOS if watches_videos() else NO_VIDEOS] if videos else []),
        _CHAT_PRIVATE if chat else _BACKGROUND_PRIVATE,
    ]
    return f"{heading}\n" + "\n".join(lines)
