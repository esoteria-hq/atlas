"""What Atlas knows: the RPC descriptors that read the user's memory for its page and change it."""

from atlas.api.contracts.memory import (
    MemoryFilesParams,
    MemoryFilesResult,
    MemoryOverviewParams,
    MemoryOverviewResult,
)
from atlas.api.contracts.memory_edits import (
    MemoryAddLineParams,
    MemoryAddLineResult,
    MemoryChangedResult,
    MemoryEditParams,
    MemoryFixLineParams,
    MemoryForgetParams,
    MemoryForgetResult,
    MemoryHeardParams,
    MemoryMarkersParams,
    MemoryMarkersResult,
    MemoryRefreshVoiceParams,
    MemoryRefreshVoiceResult,
    MemoryRemoveLineParams,
    MemoryRemoveLineResult,
    MemoryRemoveMarkerParams,
    MemoryRemoveParams,
    MemoryRestoreParams,
    MemorySaveSellingParams,
    MemoryUndoResult,
)
from atlas.api.contracts.registry_types import MethodContract

MEMORY_OVERVIEW = MethodContract(
    "memory.overview",
    MemoryOverviewParams,
    MemoryOverviewResult,
    "What Atlas keeps in mind: About you and what it remembers, each with where it came from.",
)
MEMORY_FILES = MethodContract(
    "memory.files",
    MemoryFilesParams,
    MemoryFilesResult,
    "Every memory file line by line: About you, Context, Facts, How you sell, Preferences,"
    " Your voice and Recently learned.",
)
MEMORY_EDIT = MethodContract(
    "memory.edit",
    MemoryEditParams,
    MemoryChangedResult,
    "Put a line of the overview (by its id) in the user's words.",
)
MEMORY_REMOVE = MethodContract(
    "memory.remove",
    MemoryRemoveParams,
    MemoryUndoResult,
    "Remove a line of the overview (by its id); the memory log keeps it for Undo.",
)
MEMORY_RESTORE = MethodContract(
    "memory.restore",
    MemoryRestoreParams,
    MemoryChangedResult,
    "Undo a remove or a correction: the line back where and as it was.",
)
MEMORY_ADD_LINE = MethodContract(
    "memory.add_line",
    MemoryAddLineParams,
    MemoryAddLineResult,
    "Keep a new line in About you, Context, Preferences, Facts or Your voice.",
)
MEMORY_FIX_LINE = MethodContract(
    "memory.fix_line",
    MemoryFixLineParams,
    MemoryUndoResult,
    "Correct a line of a memory file, by its words.",
)
MEMORY_REMOVE_LINE = MethodContract(
    "memory.remove_line",
    MemoryRemoveLineParams,
    MemoryRemoveLineResult,
    "Remove a line of a memory file, by its words (Your voice's Not me).",
)
MEMORY_FORGET = MethodContract(
    "memory.forget",
    MemoryForgetParams,
    MemoryForgetResult,
    "Forget a line everywhere, History and the Rolodex included, keeping a don't-relearn"
    " marker; checked after.",
)
MEMORY_MARKERS = MethodContract(
    "memory.markers",
    MemoryMarkersParams,
    MemoryMarkersResult,
    "The don't-relearn markers Forget kept.",
)
MEMORY_REMOVE_MARKER = MethodContract(
    "memory.remove_marker",
    MemoryRemoveMarkerParams,
    MemoryChangedResult,
    "Remove a don't-relearn marker: Atlas may learn that topic again.",
)
MEMORY_SAVE_SELLING = MethodContract(
    "memory.save_selling",
    MemorySaveSellingParams,
    MemoryChangedResult,
    "Answer one How you sell field; empty words clear it.",
)
MEMORY_KEEP_HEARD = MethodContract(
    "memory.keep_heard",
    MemoryHeardParams,
    MemoryChangedResult,
    "Keep a line Atlas heard from someone else: it enters its file, still theirs.",
)
MEMORY_DISMISS_HEARD = MethodContract(
    "memory.dismiss_heard",
    MemoryHeardParams,
    MemoryChangedResult,
    "Dismiss a line Atlas heard from someone else: it leaves Heard, not yet kept.",
)
MEMORY_REFRESH_VOICE = MethodContract(
    "memory.refresh_voice",
    MemoryRefreshVoiceParams,
    MemoryRefreshVoiceResult,
    "Refresh Your voice now from sent mail and edited drafts, preserving user rules.",
)

MEMORY_METHODS = (
    MEMORY_OVERVIEW,
    MEMORY_FILES,
    MEMORY_EDIT,
    MEMORY_REMOVE,
    MEMORY_RESTORE,
    MEMORY_ADD_LINE,
    MEMORY_FIX_LINE,
    MEMORY_REMOVE_LINE,
    MEMORY_FORGET,
    MEMORY_MARKERS,
    MEMORY_REMOVE_MARKER,
    MEMORY_SAVE_SELLING,
    MEMORY_KEEP_HEARD,
    MEMORY_DISMISS_HEARD,
    MEMORY_REFRESH_VOICE,
)
