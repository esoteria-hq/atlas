"""Routine configuration, execution cards and event admission dispatched on the shared socket."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api import (
    card_attention,
    executions,
    routine_run_words,
    routine_suggestions,
    routine_templates,
    routine_upcoming,
    routines,
)
from atlas.api.contracts.registry_routines import (
    EVENT_INGEST,
    EXECUTION_ASK,
    EXECUTION_ATTENTION,
    EXECUTION_GET,
    EXECUTION_LIST,
    ROUTINE_CARDS,
    ROUTINE_DELETE,
    ROUTINE_FIX,
    ROUTINE_LIST,
    ROUTINE_READ,
    ROUTINE_RESET_MEMORY,
    ROUTINE_RESTORE,
    ROUTINE_RUN,
    ROUTINE_RUN_WORDS,
    ROUTINE_SAVE,
    ROUTINE_SET,
    ROUTINE_STOP,
    ROUTINE_SUGGESTION_ADD,
    ROUTINE_SUGGESTION_DISMISS,
    ROUTINE_SUGGESTION_RESTORE,
    ROUTINE_SUGGESTIONS,
    ROUTINE_TEMPLATES,
    ROUTINE_UPCOMING,
)
from atlas.api.method_answers import answered_by

if TYPE_CHECKING:
    pass

ROUTINE_ANSWERS = (
    answered_by(EVENT_INGEST, routines.ingest),
    answered_by(EXECUTION_LIST, executions.list_cards),
    answered_by(EXECUTION_GET, executions.get),
    answered_by(EXECUTION_ASK, executions.ask),
    answered_by(EXECUTION_ATTENTION, card_attention.attention),
    answered_by(ROUTINE_CARDS, routines.cards),
    answered_by(ROUTINE_READ, routines.read),
    answered_by(ROUTINE_LIST, routines.list_routines),
    answered_by(ROUTINE_UPCOMING, routine_upcoming.upcoming),
    answered_by(ROUTINE_RUN_WORDS, routine_run_words.run_words),
    answered_by(ROUTINE_SAVE, routines.save),
    answered_by(ROUTINE_RUN, routines.run),
    answered_by(ROUTINE_SET, routines.change),
    answered_by(ROUTINE_FIX, routines.fix),
    answered_by(ROUTINE_STOP, routines.stop),
    answered_by(ROUTINE_DELETE, routines.delete),
    answered_by(ROUTINE_RESTORE, routines.restore),
    answered_by(ROUTINE_RESET_MEMORY, routines.reset_memory),
    answered_by(ROUTINE_SUGGESTIONS, routine_suggestions.list_suggestions),
    answered_by(ROUTINE_TEMPLATES, routine_templates.list_templates),
    answered_by(ROUTINE_SUGGESTION_ADD, routine_suggestions.add),
    answered_by(ROUTINE_SUGGESTION_DISMISS, routine_suggestions.dismiss),
    answered_by(ROUTINE_SUGGESTION_RESTORE, routine_suggestions.restore),
)
