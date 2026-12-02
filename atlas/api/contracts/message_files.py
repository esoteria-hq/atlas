"""Files the rep sends with a chat message, sent over the socket in chunks before it goes.

The side pane reads them back: their bytes, words and sheets, and a picture the desktop can't draw
as the engine draws it (`FilePictureResult`, a card's file's too).
"""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed


class MessageFileView(BaseModel):
    """A file on one of the rep's messages, as the session shows it."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)
    id: str
    name: str
    media_type: str
    size: int


class MessageFileStartParams(Keyed):
    """A new message file on its way into an open chat session: any kind, even one Atlas can't
    read itself; refused when empty or over its kind's most (25 MB for a picture, 200 MB for audio,
    500 MB for video, 250 MB for any other)."""

    model_config = ConfigDict(extra="forbid")
    session_id: str
    task_id: str | None = None
    question_id: str | None = None
    name: str = Field(min_length=1)
    media_type: str
    size: int = Field(ge=0)


class MessageFileStartResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str


class MessageFileWriteParams(Keyed):
    """The next chunk, base64, at most 1 MiB decoded, at `offset`: what has arrived so far."""

    model_config = ConfigDict(extra="forbid")
    file_id: str
    offset: int = Field(ge=0)
    data: str


class MessageFileWriteResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    received: int


class MessageFileReceivedParams(BaseModel):
    """A file on its way: how much of it arrived, so a send a dropped connection cut off carries
    on from there rather than starting again."""

    model_config = ConfigDict(extra="forbid")
    file_id: str


class MessageFileFinishParams(Keyed):
    """Every byte sent: kept when the size and SHA-256 (hex) match, else dropped and refused."""

    model_config = ConfigDict(extra="forbid")
    file_id: str
    sha256: str


class MessageFileFinishResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file: MessageFileView


class MessageFileRemoveParams(Keyed):
    """A file sent for a card's waiting question, taken back before the rep answers: refused
    once that question is no longer the one waiting."""

    model_config = ConfigDict(extra="forbid")
    task_id: str
    question_id: str
    file_id: str


class MessageFileRemoveResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # False when the file was not waiting on that question (already removed, or never sent).
    removed: bool


class MessageFileParams(BaseModel):
    """A file the rep sent in `session_id`, whose words, sheets or picture the side pane reads.

    Sent with a message, or with an answer to the question of the session's task; refused for one
    not sent there.
    """

    model_config = ConfigDict(extra="forbid")
    session_id: str
    file_id: str


class MessageFileReadParams(MessageFileParams):
    """A file the rep sent in `session_id`, read back a chunk (at most 1 MiB) at `offset`: to
    show a picture they sent in the chat, or play a recording."""

    offset: int = Field(default=0, ge=0)


class MessageFileReadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data: str
    next_offset: int
    eof: bool
    # The whole file's SHA-256 (hex), the same for every chunk.
    digest: str


class FilePictureResult(BaseModel):
    """A HEIC, HEIF or TIFF picture as the engine draws it for the side pane, which can't.

    Drawn as the model takes it (`atlas.pictures.for_model`): a JPEG, or a PNG when it has
    transparency, at most 2048 pixels on its long side. The rep's file stays as sent.
    """

    model_config = ConfigDict(extra="forbid")
    media_type: str
    # Base64.
    data: str
