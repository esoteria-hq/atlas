"""Routine configuration and execution RPC descriptors."""

from atlas.api.contracts.executions import (
    ExecutionAskParams,
    ExecutionAskResult,
    ExecutionAttentionParams,
    ExecutionAttentionResult,
    ExecutionGetResult,
    ExecutionListParams,
    ExecutionListResult,
    ExecutionParams,
)
from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.routine_suggestions import (
    RoutineSuggestionAddParams,
    RoutineSuggestionParams,
    RoutineSuggestionsParams,
    RoutineSuggestionsResult,
    RoutineTemplatesParams,
    RoutineTemplatesResult,
)
from atlas.api.contracts.routines import (
    EventIngestParams,
    RoutineActionParams,
    RoutineActionResult,
    RoutineCardsParams,
    RoutineCardsResult,
    RoutineFixParams,
    RoutineFixResult,
    RoutineListParams,
    RoutineListResult,
    RoutineReadParams,
    RoutineReadResult,
    RoutineRunResult,
    RoutineRunWordsParams,
    RoutineRunWordsResult,
    RoutineSaveParams,
    RoutineSaveResult,
    RoutineUpcomingParams,
    RoutineUpcomingResult,
)

ROUTINE_LIST = MethodContract(
    "routine.list",
    RoutineListParams,
    RoutineListResult,
    "Read routines and actual runs.",
)
ROUTINE_UPCOMING = MethodContract(
    "routine.upcoming",
    RoutineUpcomingParams,
    RoutineUpcomingResult,
    "Read what runs in the user's next days, Atlas's own briefs included, by day.",
)
ROUTINE_RUN_WORDS = MethodContract(
    "routine.run_words",
    RoutineRunWordsParams,
    RoutineRunWordsResult,
    "Read what one run of a routine said, whole, as its row opens.",
)
ROUTINE_SAVE = MethodContract(
    "routine.save",
    RoutineSaveParams,
    RoutineSaveResult,
    "Create or edit a routine.",
)
ROUTINE_RUN = MethodContract(
    "routine.run",
    RoutineActionParams,
    RoutineRunResult,
    "Run now without overlapping work.",
)
ROUTINE_SET = MethodContract(
    "routine.set",
    RoutineActionParams,
    RoutineActionResult,
    "Pause or enable a routine.",
)
ROUTINE_FIX = MethodContract(
    "routine.fix",
    RoutineFixParams,
    RoutineFixResult,
    "Fix a stuck routine: answer its question or make its fix; it runs once.",
)
ROUTINE_DELETE = MethodContract(
    "routine.delete",
    RoutineActionParams,
    RoutineActionResult,
    "Delete a routine.",
)
ROUTINE_STOP = MethodContract(
    "routine.stop",
    RoutineActionParams,
    RoutineActionResult,
    "Stop this goal and its derived future work.",
)
ROUTINE_RESTORE = MethodContract(
    "routine.restore",
    RoutineActionParams,
    RoutineActionResult,
    "Restore a routine.",
)
ROUTINE_RESET_MEMORY = MethodContract(
    "routine.reset_memory",
    RoutineActionParams,
    RoutineActionResult,
    "Clear a routine's remembered progress and baseline.",
)
ROUTINE_READ = MethodContract(
    "routine.read",
    RoutineReadParams,
    RoutineReadResult,
    "Read a routine sentence without scheduling it.",
)
EXECUTION_LIST = MethodContract(
    "execution.list",
    ExecutionListParams,
    ExecutionListResult,
    "Read routine execution cards.",
)
EXECUTION_GET = MethodContract(
    "execution.get",
    ExecutionParams,
    ExecutionGetResult,
    "Read a retained execution.",
)
EXECUTION_ASK = MethodContract(
    "execution.ask",
    ExecutionAskParams,
    ExecutionAskResult,
    "Discuss a selected execution.",
)
ROUTINE_CARDS = MethodContract(
    "routine.cards",
    RoutineCardsParams,
    RoutineCardsResult,
    "Read the Routine cards a conversation shows: each routine saved or changed there.",
)
ROUTINE_SUGGESTIONS = MethodContract(
    "routine.suggestions",
    RoutineSuggestionsParams,
    RoutineSuggestionsResult,
    "Read the routines Atlas suggests, each with what it found in the user's work.",
)
ROUTINE_TEMPLATES = MethodContract(
    "routine.templates",
    RoutineTemplatesParams,
    RoutineTemplatesResult,
    "Read the routines to start from, each with the apps it needs, whether they are connected and"
    " Atlas's suggestion of it while that holds.",
)
ROUTINE_SUGGESTION_ADD = MethodContract(
    "routine.suggestion_add",
    RoutineSuggestionAddParams,
    RoutineSaveResult,
    "Save a suggestion as the user's routine, in the words they changed it to; their Add is the"
    " ask.",
)
ROUTINE_SUGGESTION_DISMISS = MethodContract(
    "routine.suggestion_dismiss",
    RoutineSuggestionParams,
    RoutineActionResult,
    "Hide a suggestion for 30 days.",
)
ROUTINE_SUGGESTION_RESTORE = MethodContract(
    "routine.suggestion_restore",
    RoutineSuggestionParams,
    RoutineActionResult,
    "Bring back a dismissed suggestion.",
)
EXECUTION_ATTENTION = MethodContract(
    "execution.attention",
    ExecutionAttentionParams,
    ExecutionAttentionResult,
    "Not now sets the card aside until 8am the next morning in the user's time zone; Dismiss"
    " removes it for good with the approval cards its work prepared. Work, Open items and action"
    " permission stay as they are.",
)
EVENT_INGEST = MethodContract(
    "event.ingest",
    EventIngestParams,
    RoutineRunResult,
    "Accept a supported event once under a saved standing instruction.",
)

ROUTINE_METHODS = (
    ROUTINE_LIST,
    ROUTINE_UPCOMING,
    ROUTINE_RUN_WORDS,
    ROUTINE_SAVE,
    ROUTINE_RUN,
    ROUTINE_SET,
    ROUTINE_FIX,
    ROUTINE_DELETE,
    ROUTINE_STOP,
    ROUTINE_RESTORE,
    ROUTINE_RESET_MEMORY,
    ROUTINE_READ,
    EXECUTION_LIST,
    EXECUTION_GET,
    EXECUTION_ASK,
    ROUTINE_CARDS,
    ROUTINE_SUGGESTIONS,
    ROUTINE_TEMPLATES,
    ROUTINE_SUGGESTION_ADD,
    ROUTINE_SUGGESTION_DISMISS,
    ROUTINE_SUGGESTION_RESTORE,
    EXECUTION_ATTENTION,
    EVENT_INGEST,
)
