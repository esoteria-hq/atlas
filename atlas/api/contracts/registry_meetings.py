"""Meetings over /ws: the calendar, a meeting, its recording and transcript, and asking about it."""

from atlas.api.contracts.meetings import (
    CalendarCreateParams,
    CalendarCreateResult,
    CalendarListParams,
    CalendarListResult,
    CalendarSelectParams,
    CalendarSelectResult,
    MeetingAnswerResult,
    MeetingAskParams,
    MeetingGetResult,
    MeetingHistoryResult,
    MeetingParams,
    RecordingChangeParams,
    RecordingParams,
    RecordingRegisterParams,
    RecordingRegisterResult,
    RecordingRenameParams,
    SpeakerRenameParams,
    TranscriptDownloadResult,
)
from atlas.api.contracts.registry_types import MethodContract

CALENDAR_SELECT = MethodContract(
    "calendar.select",
    CalendarSelectParams,
    CalendarSelectResult,
    "Choose one connected account's calendar.",
)
CALENDAR_LIST = MethodContract(
    "calendar.list",
    CalendarListParams,
    CalendarListResult,
    "The connected account's primary calendar in a date window, with retained recordings.",
)
CALENDAR_CREATE = MethodContract(
    "calendar.create",
    CalendarCreateParams,
    CalendarCreateResult,
    "Create the invite on the connected primary calendar; submitting authorizes invitations."
    " Who decided it is `by`, pressed (the default) or spoken; a spoken invite the floor holds"
    " (more than ten guests) creates nothing and returns its pending `card` instead.",
)
RECORDING_RENAME = MethodContract(
    "recording.rename",
    RecordingRenameParams,
    MeetingGetResult,
    "Rename an off-calendar meeting without changing its recording or saved Page ask.",
)
MEETING_GET = MethodContract(
    "meeting.get",
    MeetingParams,
    MeetingGetResult,
    "A retained calendar occurrence and its latest recording, with its newest write-up in"
    " parts (summary, decisions, risks, and the promises made in this meeting only) once"
    " Atlas has read it.",
)
RECORDING_REGISTER = MethodContract(
    "recording.register",
    RecordingRegisterParams,
    RecordingRegisterResult,
    "Register completed audio before its authenticated upload; a repeated id is idempotent.",
)
MEETING_ASK = MethodContract(
    "meeting.ask",
    MeetingAskParams,
    MeetingAnswerResult,
    "Start meeting work before progress events; read results through its task and history.",
)
MEETING_HISTORY = MethodContract(
    "meeting.history",
    MeetingParams,
    MeetingHistoryResult,
    "The questions and answers kept on this meeting's page.",
)
RECORDING_RETRY = MethodContract(
    "recording.retry",
    RecordingChangeParams,
    RecordingRegisterResult,
    "Retry failed transcription from retained audio, without recording the call again.",
)
TRANSCRIPT_DOWNLOAD = MethodContract(
    "transcript.download",
    RecordingParams,
    TranscriptDownloadResult,
    "A plain-text transcript with timestamps, speaker names and capture caveats.",
)
TRANSCRIPT_RENAME_SPEAKER = MethodContract(
    "transcript.rename-speaker",
    SpeakerRenameParams,
    RecordingRegisterResult,
    "Correct a speaker name on every transcript turn, preserved in downloads and Page asks.",
)

MEETING_METHODS = (
    CALENDAR_SELECT,
    CALENDAR_LIST,
    CALENDAR_CREATE,
    RECORDING_RENAME,
    MEETING_GET,
    RECORDING_REGISTER,
    MEETING_ASK,
    MEETING_HISTORY,
    RECORDING_RETRY,
    TRANSCRIPT_DOWNLOAD,
    TRANSCRIPT_RENAME_SPEAKER,
)
