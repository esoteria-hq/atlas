"""Routine configuration, execution cards and event admission dispatched on the shared socket."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api import (
    card_attention,
    executions,
    routine_actions,
    routine_run_words,
    routine_suggestions,
    routine_templates,
    routine_upcoming,
    routines,
)
from atlas.api.method_answers import rpc

if TYPE_CHECKING:
    pass

ROUTINE_ANSWERS = (
    rpc(
        "event.ingest",
        routines.ingest,
        "Accept a supported event once under a saved standing instruction.",
    ),
    rpc("execution.list", executions.list_cards, "Read routine execution cards."),
    rpc("execution.get", executions.get, "Read a retained execution."),
    rpc("execution.ask", executions.ask, "Discuss a selected execution."),
    rpc(
        "execution.attention",
        card_attention.attention,
        (
            "Not now sets the card aside until 8am the next morning in the user's time zone;"
            " Dismiss removes it for good with the approval cards its work prepared. Work, Open"
            " items and action permission stay as they are."
        ),
    ),
    rpc(
        "routine.cards",
        routines.cards,
        ("Read the Routine cards a conversation shows: each routine saved or changed there."),
    ),
    rpc("routine.read", routines.read, "Read a routine sentence without scheduling it."),
    rpc("routine.list", routines.list_routines, "Read routines and actual runs."),
    rpc(
        "routine.upcoming",
        routine_upcoming.upcoming,
        ("Read what runs in the user's next days, Atlas's own briefs included, by day."),
    ),
    rpc(
        "routine.run_words",
        routine_run_words.run_words,
        "Read what one run of a routine said, whole, as its row opens.",
    ),
    rpc("routine.save", routines.save, "Create or edit a routine."),
    rpc("routine.run", routines.run, "Run now without overlapping work."),
    rpc("routine.set", routine_actions.set_routine, "Pause or enable a routine."),
    rpc(
        "routine.mute",
        routine_actions.mute_routine,
        "Mute or unmute a routine's normal delivery without pausing it.",
    ),
    rpc(
        "routine.fix",
        routines.fix,
        "Fix a stuck routine: answer its question or make its fix; it runs once.",
    ),
    rpc("routine.stop", routines.stop, "Stop this goal and its derived future work."),
    rpc("routine.delete", routines.delete, "Delete a routine."),
    rpc("routine.restore", routines.restore, "Restore a routine."),
    rpc(
        "routine.reset_memory",
        routines.reset_memory,
        "Clear a routine's remembered progress and baseline.",
    ),
    rpc(
        "routine.suggestions",
        routine_suggestions.list_suggestions,
        ("Read the routines Atlas suggests, each with what it found in the user's work."),
    ),
    rpc(
        "routine.templates",
        routine_templates.list_templates,
        (
            "Read the routines to start from, each with the apps it needs, whether they are"
            " connected and Atlas's suggestion of it while that holds."
        ),
    ),
    rpc(
        "routine.suggestion_add",
        routine_suggestions.add,
        (
            "Save a suggestion as the user's routine, in the words they changed it to; their"
            " Add is the ask."
        ),
    ),
    rpc(
        "routine.suggestion_dismiss", routine_suggestions.dismiss, "Hide a suggestion for 30 days."
    ),
    rpc(
        "routine.suggestion_restore",
        routine_suggestions.restore,
        "Bring back a dismissed suggestion.",
    ),
)
