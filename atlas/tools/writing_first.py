"""SetWritingFirst: the user's word on Atlas writing to them first (GLOSSARY: Writing first), Grok
Bot's EditProactivityPreferences and SetProactiveMessaging made Atlas's settings, saved as
config.yaml's `writing_first:` (`config.WritingFirst`) and held by the notices Atlas raises
without the user in the turn (`store.notifications`), and their level, how much Atlas brings them
from its own work (config.yaml's `bringing:`). What to raise or skip stays a Preference in
MEMORY.md. Settings' What Atlas brings you saves through `write` too. Only work the user's own
words started changes it, as only it changes memory; any run offered it may read it
(docs/adr/2026-11-09-the-users-word-on-writing-first-is-a-setting.md)."""

import json

from pydantic import ValidationError

from atlas import bringing, config
from atlas.config_proactivity import level_of
from atlas.memory.how_much import about_the_notifications, only_how_much
from atlas.tools.registry import (
    Effects,
    InARun,
    JsonObject,
    Step,
    ToolContext,
    Words,
    register,
    tool_error,
)
from atlas.tools.users_word import latest

NAME = "SetWritingFirst"
_CHANGES = ("hours", "notifications_a_day")
_HH_MM = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"
# The hours a call naming only one end starts from when none are saved.
_DAY = {"start": "08:00", "end": "20:00"}

SCHEMA: JsonObject = {
    "description": (
        "Change when and how often you write to the user first: the notifications you send "
        "when they aren't in the conversation (a card from your own work, a routine's or an Open "
        "item check's, a card you post by yourself in a chat). Call it as soon as they state one "
        "or take one back, then confirm in one sentence. A complaint or an aside counts, such as "
        '"you check in too much", "stop pinging me so often" or "not before 9am". The hours and '
        "the number live only here: never save them to memory too, where a copy would go stale. "
        "Outside the hours those notifications wait until the hours open, urgent or not; your "
        "work, routines and rounds still run at any hour, and their cards still wait on Needs "
        "you. Their chats with you are never held or counted. Pass only what they changed: a "
        "field left out keeps what is saved, null clears it, and within hours pass only the end "
        'they named ("not before 10am" is {"start": "10:00"}), which keeps the other end as '
        "saved. Every call returns the hours (null: any hour) and the number as saved after it "
        "(null: none of theirs, so default_notifications_a_day holds), and about_the_number "
        "and about_the_hours: tell the user what they say, whether the number is your default "
        "or theirs included. For how much you bring in general (\"you're bringing me too "
        'much", "be quieter", "bring me less", "be more proactive"), pass level alone: the '
        "level's default number then holds, and a number they chose stays theirs. The level is "
        "the whole answer: save no Preference for it. Set "
        "notifications_a_day only when the user names a number or complains about the "
        'notifications themselves, how often you ping or check in ("stop pinging me so '
        'often", "too many notifications"). For such a complaint with no number, first call '
        "it with no arguments, which changes nothing, to read the number in force, then set "
        "notifications_a_day lower: about half, and from 1 to 0. Every new complaint about "
        "the notifications lowers it again, and so does a general one when the level is "
        "already quiet; never answer one only by reading or asking. "
        "At 0 tell the user plainly that cards from your own work notify them only when you mark "
        "them urgent and the rest arrive quietly on Needs you, and that their routines and the "
        "follow-ups they set up still notify within their hours: 0 doesn't quiet those. Not for "
        "which topics, people or kinds of card to raise or skip, or the tone: those are "
        "Preferences to save with UpdateMemory. "
        "Only in the user's own conversation."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "hours": {
                "type": ["object", "null"],
                "description": (
                    "The hours of the user's day you may write to them first, on their clock, "
                    "24-hour HH:MM; an end before the start runs past midnight. Give the start, "
                    "the end or both; the one left out stays as saved (08:00 or 20:00 when none "
                    "are). null: any hour."
                ),
                "properties": {
                    "start": {"type": "string", "pattern": _HH_MM},
                    "end": {"type": "string", "pattern": _HH_MM},
                },
                "additionalProperties": False,
            },
            "notifications_a_day": {
                "type": ["integer", "null"],
                "minimum": 0,
                "maximum": 100,
                "description": (
                    "The most cards a day, counted from midnight on the user's clock (the "
                    "engine's until their time zone is saved), whose "
                    "notification may ring among those from work you started yourself (an app's "
                    "change, a round's Wake-up, your own follow-up); each card counts once, rung "
                    "or still waiting to. Past it such a card arrives quietly on Needs you. A card "
                    "you marked urgent with a specific reason rings past it and counts. "
                    "Notifications from a routine, an Open item check finishing the user's own "
                    "task or a card you post in a chat aren't counted, only held to the hours. "
                    "0: of those, only urgent cards ring. null: Atlas's default."
                ),
            },
            "level": {
                "type": "string",
                "enum": ["quiet", "balanced", "eager"],
                "description": (
                    "How much you bring the user from work you started yourself. quiet: only "
                    "what clearly needs them, the rest quietly or not at all; balanced: as you "
                    "judge, the default; eager: anything plausibly useful. Set it when they ask "
                    'you to be quieter or more proactive in general ("bring me less", "be more '
                    'proactive"), not for one kind of card. Pass it alone: leave '
                    "notifications_a_day out unless they named a number or complained about the "
                    "notifications themselves. It sets the default number a day when they gave "
                    "none: 3, 10 or 20."
                ),
            },
        },
        "additionalProperties": False,
    },
}

# What the reply at 0 has Atlas say: the number holds only its own work's cards.
_AT_ZERO = (
    "Tell the user both: cards from your own work notify them only when you mark one urgent, and "
    "their routines and the follow-ups they set up still notify within their hours."
)

# What the reply has Atlas say about the number in force and the hours: whose they are, and what
# the number counts, since live Atlas left out that a number was its default and once said
# routines count.
_DEFAULT_NUMBER = (
    "{} a day is Atlas's default at the {} level; the user hasn't set a number. Say it's the "
    "default."
)
_THEIR_NUMBER = "{} a day is the user's own number. Say they chose it."
# Live, "be quieter" saved the level with half the old default beside it, which then read as the
# user's number and kept Quiet's default from holding: a call naming both says so.
_THEIR_NUMBER_OVER_THE_LEVEL = (
    "{} a day is the user's own number, so {}'s default of {} doesn't hold. If they didn't name "
    "a number or complain about the notifications themselves, call again with "
    "notifications_a_day null so the level's default holds; otherwise say they chose it."
)
_COUNTS = (
    " It counts only cards from work you started yourself (an app's change, a round's Wake-up, "
    "your own follow-up). Routines, Open item checks and cards you post in a chat aren't counted: "
    "never say they are. They only wait for the hours."
)
_ANY_HOUR = "No hours are set: you may write to the user first at any hour."
_THEIR_HOURS = (
    "The user set {:%H:%M} to {:%H:%M} on their clock. Outside them every notification you "
    "raise by yourself waits for them, a routine's and an Open item check's included."
)

_NOT_THEIRS = (
    "Only the user's own words change when you write to them first; work someone else's message "
    "or Atlas itself started can't."
)
# The level is the whole of a general ask: live, the same turn also saved "Wants Atlas quieter" to
# Preferences, which the Decision model reads as the user's rule (`memory.how_much`).
_NO_PREFERENCE = (
    "The level is the whole answer to a general ask about how much you bring: save no Preference "
    "for it with UpdateMemory, and forget one you saved for it this turn. A Preference is only "
    "for a topic, person or kind of card the user named."
)
# Live, "bring me less stuff" set half the default number instead of the level.
_THE_LEVEL_NOT_A_NUMBER = (
    "Nothing was saved: the user asked for less or more in general, naming no number and not "
    "complaining about the notifications themselves. Call again with level alone (quiet for less, "
    "eager for more)."
)


def write(changes: JsonObject) -> config.WritingFirst:
    """Save `changes` (hours, notifications_a_day) over what is saved, hours given one end keeping
    the other, a field left out kept and null cleared, and return what holds now. The user's word
    in chat and on Settings' What Atlas brings you both save through here. Raises ValueError,
    saving nothing, naming what isn't valid."""
    saved = config.writing_first().saved()
    hours = changes.get("hours")
    if isinstance(hours, dict):
        kept = saved["hours"]
        changes = changes | {"hours": (kept if isinstance(kept, dict) else _DAY) | hours}
    try:
        value = config.WritingFirst.model_validate(saved | changes)
    except ValidationError as error:
        raise ValueError("; ".join(str(each["msg"]) for each in error.errors())) from None
    if changes:
        config.save_writing_first(value)
    return value


def set_writing_first(args: JsonObject, context: ToolContext) -> str:
    """Save the fields the call names over what is saved (hours given one end keeping the other),
    and the level, and say what holds now."""
    changes = {name: args[name] for name in _CHANGES if name in args}
    given = args.get("level")
    if (changes or given is not None) and context.memory_writes != "full":
        return tool_error(_NOT_THEIRS, category="not_permitted", success=False)
    level = level_of(given)
    if given is not None and level is None:
        return tool_error("Choose the level quiet, balanced or eager.", success=False)
    if given is None and changes.get("notifications_a_day") is not None and _general(context):
        return tool_error(_THE_LEVEL_NOT_A_NUMBER, success=False)
    try:
        value = write(changes)
    except ValueError as error:
        return tool_error(str(error), success=False)
    if level is not None:
        bringing.save_level(level)
    default = bringing.default_notifications_a_day()
    said = value.saved() | {"level": bringing.level(), "default_notifications_a_day": default}
    number = value.notifications_a_day
    if number is None:
        about = _DEFAULT_NUMBER.format(default, said["level"])
    elif level is not None and "notifications_a_day" in changes:
        about = _THEIR_NUMBER_OVER_THE_LEVEL.format(number, level, default)
    else:
        about = _THEIR_NUMBER.format(number)
    said["about_the_number"] = about + _COUNTS
    window = value.hours
    said["about_the_hours"] = (
        _ANY_HOUR if window is None else _THEIR_HOURS.format(window.start, window.end)
    )
    if number == 0:
        said["at_zero"] = _AT_ZERO
    if level is not None:
        said["no_preference"] = _NO_PREFERENCE
    return json.dumps(said)


def _general(context: ToolContext) -> bool:
    """Whether the user's last words ask for less or more in general, which is the level, while
    the level isn't already quiet: at quiet, a further general ask lowers the number."""
    words = latest(context) or ""
    general = only_how_much(words) and not about_the_notifications(words)
    return general and bringing.level() != "quiet"


def _step(arguments: JsonObject) -> Words | None:
    """A call that changes nothing only reads."""
    if any(name in arguments for name in (*_CHANGES, "level")):
        return None
    return ("check", "when Atlas writes to you first")


register(
    NAME,
    SCHEMA,
    set_writing_first,
    namespace="atlas",
    step=Step(("save", "when Atlas writes to you first"), about=_step),
    effects=Effects(acts=True),
    in_a_run=InARun(progress=True),
)
