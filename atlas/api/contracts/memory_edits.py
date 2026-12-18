"""Changing what Atlas knows: the user's edits, removes, undos, new lines and How you sell answers.

The user also keeps or dismisses a line Atlas heard from someone else, forgets a line everywhere
(keeping a "don't relearn" marker) and removes a marker.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from atlas.api.contracts.request_keys import Keyed

# A memory file a line lives in, and one a line can be added to.
type MemoryFile = Literal["about", "context", "preferences", "business", "voice"]
type AddableFile = Literal["about", "context", "preferences", "business", "voice"]
type VoiceRefreshStatus = Literal["started", "already_running", "no_mail", "disabled", "held"]
# Where Forget looks for the words, as memory.forget names a store still holding them; "open
# chats" are the sessions' frozen prompts, built again from memory when one held the line.
type ForgetStore = Literal[
    "USER.md",
    "MEMORY.md",
    "Archived memory",
    "daily files",
    "memory log",
    "LESSONS.md",
    "NOW.md",
    "HARNESS_STATE.json",
    "YOUR_VOICE.md",
    "Rolodex",
    "Rolodex notes",
    "Glances",
    "open chats",
]


class MemoryEditParams(Keyed):
    """`text`: the line's new words (a How you sell answer's words alone)."""

    model_config = ConfigDict(extra="forbid")
    id: str
    text: str


class MemoryRemoveParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    id: str


class MemoryUndoResult(BaseModel):
    """`undo`: what memory.restore takes to put the line back where and as it was."""

    model_config = ConfigDict(extra="forbid")
    undo: str


class MemoryRestoreParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    undo: str


class MemoryAddLineParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    file: AddableFile
    text: str


class MemoryAddLineResult(BaseModel):
    """`added`: false when the file had the line already."""

    model_config = ConfigDict(extra="forbid")
    added: bool


class MemoryFixLineParams(Keyed):
    """`line`: the words the page shows; `to`: what's right."""

    model_config = ConfigDict(extra="forbid")
    file: MemoryFile
    line: str
    to: str


class MemoryRemoveLineParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    file: MemoryFile
    text: str


class MemoryRemoveLineResult(BaseModel):
    """`undo`: null when the line was already gone."""

    model_config = ConfigDict(extra="forbid")
    undo: str | None


class MemorySaveSellingParams(Keyed):
    """`key`: one of SELLING_LABELS; empty `value` clears the answer."""

    model_config = ConfigDict(extra="forbid")
    key: str
    value: str


class MemoryHeardParams(Keyed):
    """`key`: a heard line's key, as memory.files lists it under Heard, not yet kept."""

    model_config = ConfigDict(extra="forbid")
    key: str


class MemoryChangedResult(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MemoryRefreshVoiceParams(Keyed):
    """Trigger an on-demand refresh of YOUR_VOICE.md from sent mail and edited drafts."""

    model_config = ConfigDict(extra="forbid")


class MemoryRefreshVoiceResult(BaseModel):
    """Whether the refresh started, was already running, or had no mail to learn from."""

    model_config = ConfigDict(extra="forbid")
    status: VoiceRefreshStatus


class MemoryForgetParams(Keyed):
    """`text`: the line's words as the page shows them (a How you sell answer's whole line).
    They are forgotten wherever Atlas keeps them, whichever file the line was in."""

    model_config = ConfigDict(extra="forbid")
    text: str


class MemoryMarker(BaseModel):
    """A "don't relearn" marker: what one Forget keeps out until the marker is removed. `topics`:
    the topic of each wording the forgotten line had, in a few of its words, the forgotten
    wording's first; `topic`: that first one, which a 0.1.10 desktop's type still names. `at`:
    Unix seconds it was kept."""

    model_config = ConfigDict(extra="forbid")
    id: int
    topic: str
    topics: list[str]
    at: float


class MemoryForgetResult(BaseModel):
    """`still_in`: the stores Atlas found still holding the words when it checked after
    forgetting them; empty means forgotten everywhere."""

    model_config = ConfigDict(extra="forbid")
    marker: MemoryMarker
    still_in: list[ForgetStore]


class MemoryMarkersParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MemoryMarkersResult(BaseModel):
    """Every "don't relearn" marker, oldest first."""

    model_config = ConfigDict(extra="forbid")
    markers: list[MemoryMarker]


class MemoryRemoveMarkerParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    id: int


type MemoryImportSource = Literal["chatgpt", "claude", "grok", "paste"]
type MemoryImportTarget = Literal["about", "context", "preferences", "business", "rolodex"]
type MemoryImportStatus = Literal["ready", "scrubbed", "forgotten", "duplicate", "threat"]


class MemoryImportItem(BaseModel):
    """One parsed line from a ChatGPT, Claude, Grok, or pasted memory export."""

    model_config = ConfigDict(extra="forbid")
    id: str
    target: MemoryImportTarget
    text: str
    status: MemoryImportStatus
    note: str | None = None
    person_name: str | None = None
    obfuscated_secret: bool = False


class MemoryImportPreviewParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: MemoryImportSource
    raw_text: str


class MemoryImportPreviewResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[MemoryImportItem]
    ready_count: int
    protected_count: int


class MemoryImportCommitItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: MemoryImportTarget
    text: str
    person_name: str | None = None


class MemoryImportCommitParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    source: MemoryImportSource
    items: list[MemoryImportCommitItem]


class MemoryImportCommitResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    imported: int
    skipped_forgotten: int
    skipped_secret: int
    skipped_duplicate: int
    rolodex_added: int
