"""Chat's own RPC descriptors beside the session methods: files sent with a message (read back for
the side pane in the shapes a published file's reads answer, a picture the desktop can't draw as
the engine draws it), a voice memo's speech, the user's thumbs on a reply, the rail's session
marks, the Connect cards, the Secure Forms, the saved-login rows and the coding job cards."""

from atlas.api.contracts.artifacts import ArtifactSheetsResult, ArtifactTextResult
from atlas.api.contracts.coding_jobs import (
    CodingJobDiffParams,
    CodingJobDiffResult,
    CodingJobListParams,
    CodingJobListResult,
    CodingJobOpenFolderParams,
    CodingJobOpenFolderResult,
    CodingJobReplyParams,
    CodingJobReplyResult,
    CodingJobStopParams,
    CodingJobStopResult,
    CodingJobWorkParams,
    CodingJobWorkResult,
)
from atlas.api.contracts.connect_cards import (
    ConnectCardListParams,
    ConnectCardListResult,
    ConnectCardNotNowParams,
    ConnectCardNotNowResult,
    ConnectCardSaveKeyParams,
    ConnectCardSaveKeyResult,
)
from atlas.api.contracts.message_files import (
    FilePictureResult,
    MessageFileFinishParams,
    MessageFileFinishResult,
    MessageFileParams,
    MessageFileReadParams,
    MessageFileReadResult,
    MessageFileReceivedParams,
    MessageFileRemoveParams,
    MessageFileRemoveResult,
    MessageFileStartParams,
    MessageFileStartResult,
    MessageFileWriteParams,
    MessageFileWriteResult,
)
from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.saved_logins import (
    SavedLoginListParams,
    SavedLoginListResult,
    SavedLoginParams,
    SavedLoginResult,
)
from atlas.api.contracts.secure_forms import (
    SecureFormListParams,
    SecureFormListResult,
    SecureFormParams,
    SecureFormResult,
    SecureFormSubmitParams,
)
from atlas.api.contracts.stored_sessions import ReplyRateParams, ReplyRateResult
from atlas.api.contracts.tasks import SessionMarksParams, SessionMarksResult
from atlas.api.contracts.voice_memos import (
    VoiceMemoAudioParams,
    VoiceMemoAudioResult,
    VoiceMemoParams,
    VoiceMemoSegmentsResult,
)

VOICE_MEMO_SEGMENTS = MethodContract(
    "voice_memo.segments",
    VoiceMemoParams,
    VoiceMemoSegmentsResult,
    "The stretches a voice memo Atlas sent is spoken in, in order, and whether words past the"
    " last are left unspoken. Refused (invalid params) for a call that sent no memo.",
)
VOICE_MEMO_AUDIO = MethodContract(
    "voice_memo.audio",
    VoiceMemoAudioParams,
    VoiceMemoAudioResult,
    "One stretch of a voice memo, spoken: made by Atlas's voice the first time it is asked"
    " for and kept, so playing it again costs nothing. Refused (unavailable) when the voice"
    " can't speak it now, with why.",
)
CONNECT_CARD_LIST = MethodContract(
    "connect_card.list",
    ConnectCardListParams,
    ConnectCardListResult,
    "The chat's Connect cards, oldest first, each under the reply whose AskToConnect step"
    " asked: waiting, connected or Not now.",
)
CONNECT_CARD_NOT_NOW = MethodContract(
    "connect_card.not_now",
    ConnectCardNotNowParams,
    ConnectCardNotNowResult,
    "The user's Not now on a waiting Connect card: their reply, so Atlas carries the chat on"
    " doing what it can without that connector. Connecting it (any account of it, connected"
    " after Atlas asked) is the other reply, which the engine notices by itself. Refused"
    " (invalid params) for a card no longer waiting.",
)
CONNECT_CARD_SAVE_KEY = MethodContract(
    "connect_card.save_key",
    ConnectCardSaveKeyParams,
    ConnectCardSaveKeyResult,
    "Save on a waiting Connect card that asks for its app's key (`key_help`): the key is"
    " tested and kept exactly as `connection.add_key` does, and once it connects the card"
    ' settles and the chat carries on ("I connected Instantly: carry on."), the model never'
    " seeing the key. A key the app refuses is answered with its words and the card waits"
    " on. Refused (invalid params) for a card no longer waiting or one that doesn't ask for a"
    " key.",
)
SECURE_FORM_LIST = MethodContract(
    "secure_form.list",
    SecureFormListParams,
    SecureFormListResult,
    "The chat's Secure Forms, oldest first, each under the reply whose RequestUserForm step"
    " asked: waiting, filled, declined, done on the screen or ended. Never a value.",
)
SECURE_FORM_SUBMIT = MethodContract(
    "secure_form.submit",
    SecureFormSubmitParams,
    SecureFormResult,
    "The user's values for a waiting Secure Form, one per field: the engine holds them in"
    " memory only, has the cloud computer type them into the page, and carries the work on"
    " with a receipt per field. Never stored, logged or answered back. Refused (invalid"
    " params) for a form no longer waiting or a value missing; unavailable, the form still"
    " waiting, when the cloud computer couldn't fill it.",
)
SECURE_FORM_DISMISS = MethodContract(
    "secure_form.dismiss",
    SecureFormParams,
    SecureFormResult,
    "The user's Dismiss on a waiting Secure Form: declined, and the work carries on without"
    " it. Refused (invalid params) for a form no longer waiting.",
)
SECURE_FORM_ON_SCREEN = MethodContract(
    "secure_form.on_screen",
    SecureFormParams,
    SecureFormResult,
    "The user's Do it on the screen on a waiting Secure Form: the engine hands them the cloud"
    " computer (as screen.take_over), and their Hand back with continue_session carries the"
    " work on. Refused (invalid params) for a form no longer waiting.",
)
SAVED_LOGIN_LIST = MethodContract(
    "saved_login.list",
    SavedLoginListParams,
    SavedLoginListResult,
    "The chat's saved-login rows, oldest first, each under the reply whose browser_fill or"
    " password_manager step made it: asking, filling, filled, failed, declined or ended. The"
    " username is the user's to see; never a password.",
)
SAVED_LOGIN_ALLOW = MethodContract(
    "saved_login.allow",
    SavedLoginParams,
    SavedLoginResult,
    "The user's Allow, by click only, on a Vault login's ask before filling a website it isn't"
    " saved for: the website is added to the login, the page in front is filled if still on"
    " it, and the chat carries on with the outcome. Refused (invalid params) for a row no"
    " longer asking.",
)
SAVED_LOGIN_DECLINE = MethodContract(
    "saved_login.decline",
    SavedLoginParams,
    SavedLoginResult,
    "The user's Don't allow on a Vault login's ask: nothing is filled or saved, and the chat"
    " carries on told so. Refused (invalid params) for a row no longer asking.",
)
MESSAGE_FILE_START = MethodContract(
    "message_file.start",
    MessageFileStartParams,
    MessageFileStartResult,
    "Begin sending a file with the user's next message in an open chat session.",
)
MESSAGE_FILE_WRITE = MethodContract(
    "message_file.write",
    MessageFileWriteParams,
    MessageFileWriteResult,
    "Send the file's next chunk.",
)
MESSAGE_FILE_RECEIVED = MethodContract(
    "message_file.received",
    MessageFileReceivedParams,
    MessageFileWriteResult,
    "How much of a file on its way has arrived: the offset its next chunk goes at.",
)
MESSAGE_FILE_FINISH = MethodContract(
    "message_file.finish",
    MessageFileFinishParams,
    MessageFileFinishResult,
    "Check the file whole and keep it.",
)
MESSAGE_FILE_REMOVE = MethodContract(
    "message_file.remove",
    MessageFileRemoveParams,
    MessageFileRemoveResult,
    "Take a file back from a card's waiting question before answering it. Refused (-32602)"
    " once that question is no longer waiting.",
)
MESSAGE_FILE_READ = MethodContract(
    "message_file.read",
    MessageFileReadParams,
    MessageFileReadResult,
    "Read back a chunk of a file the user sent in a chat, to show it there. Refused (-32602)"
    " for a file not sent in that chat.",
)
MESSAGE_FILE_TEXT = MethodContract(
    "message_file.text",
    MessageFileParams,
    ArtifactTextResult,
    "A file the user sent in a chat as its words, read as data, for the side pane: a Word or"
    " PowerPoint file, a notebook or an email file. Refused (-32602) for a file not sent in"
    " that chat, or one with no words Atlas can read.",
)
MESSAGE_FILE_SHEETS = MethodContract(
    "message_file.sheets",
    MessageFileParams,
    ArtifactSheetsResult,
    "A workbook the user sent in a chat as its sheets, cut to the side pane's grid. Refused"
    " (-32602) for a file not sent in that chat, or one that isn't a readable workbook.",
)
MESSAGE_FILE_PICTURE = MethodContract(
    "message_file.picture",
    MessageFileParams,
    FilePictureResult,
    "A picture the user sent in a chat as the engine draws it for the side pane (the desktop"
    " can't draw an iPhone's HEIC or a TIFF): a JPEG, or a PNG with transparency, at most"
    " 2048 pixels on its long side. Refused (-32602) for a file not sent in that chat, one"
    " that isn't a picture, or one Atlas can't open.",
)
REPLY_RATE = MethodContract(
    "reply.rate",
    ReplyRateParams,
    ReplyRateResult,
    "The user's thumbs up or down on the reply to their message in a stored chat session, or"
    " none. Refused (-32602) for a message that isn't the user's there or has no reply yet.",
)
CODING_JOB_LIST = MethodContract(
    "coding_job.list",
    CodingJobListParams,
    CodingJobListResult,
    "The coding jobs the chat launched or watches, oldest first, each as its card, which shows"
    " under any message listing the job: the coding agent, where it runs, how it stands, the"
    " Repository, its branch, change counts, pull request and its state, and the files it saved.",
)
CODING_JOB_WORK = MethodContract(
    "coding_job.work",
    CodingJobWorkParams,
    CodingJobWorkResult,
    "A coding job's own work as it stands, for its view (the card's Open): its card, its"
    " conversation and the steps the coding agent took, its summary and commits. Reading it asks"
    " nothing of the job. Refused (-32602) for a job that doesn't exist or was deleted.",
)
CODING_JOB_STOP = MethodContract(
    "coding_job.stop",
    CodingJobStopParams,
    CodingJobStopResult,
    "The user's Stop on a coding job card: the job is cancelled, and the run that launched it is"
    " told it ended. A job that already ended answers its card as it stands.",
)
CODING_JOB_DIFF = MethodContract(
    "coding_job.diff",
    CodingJobDiffParams,
    CodingJobDiffResult,
    "The changed files and bounded unified diff for a coding job, read where the job runs."
    " Refused (-32602) for a job that doesn't exist or was deleted.",
)
CODING_JOB_REPLY = MethodContract(
    "coding_job.reply",
    CodingJobReplyParams,
    CodingJobReplyResult,
    "Send a direct user follow-up, steer, or retry to a coding job from its card or side pane."
    " Refused (-32602) for a job that doesn't exist or was deleted.",
)
CODING_JOB_OPEN_FOLDER = MethodContract(
    "coding_job.open_folder",
    CodingJobOpenFolderParams,
    CodingJobOpenFolderResult,
    "Open a local coding job's repository folder on the user's computer.",
)
SESSION_MARKS = MethodContract(
    "session.marks",
    SessionMarksParams,
    SessionMarksResult,
    "Which sessions Atlas works in or wait on you.",
)

CHAT_METHODS = (
    VOICE_MEMO_SEGMENTS,
    VOICE_MEMO_AUDIO,
    CONNECT_CARD_LIST,
    CONNECT_CARD_NOT_NOW,
    CONNECT_CARD_SAVE_KEY,
    SECURE_FORM_LIST,
    SECURE_FORM_SUBMIT,
    SECURE_FORM_DISMISS,
    SECURE_FORM_ON_SCREEN,
    SAVED_LOGIN_LIST,
    SAVED_LOGIN_ALLOW,
    SAVED_LOGIN_DECLINE,
    CODING_JOB_LIST,
    CODING_JOB_STOP,
    CODING_JOB_WORK,
    CODING_JOB_DIFF,
    CODING_JOB_REPLY,
    CODING_JOB_OPEN_FOLDER,
    MESSAGE_FILE_START,
    MESSAGE_FILE_WRITE,
    MESSAGE_FILE_RECEIVED,
    MESSAGE_FILE_FINISH,
    MESSAGE_FILE_REMOVE,
    MESSAGE_FILE_READ,
    MESSAGE_FILE_TEXT,
    MESSAGE_FILE_SHEETS,
    MESSAGE_FILE_PICTURE,
    REPLY_RATE,
    SESSION_MARKS,
)
