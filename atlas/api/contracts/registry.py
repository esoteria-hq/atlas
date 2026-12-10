"""Every WebSocket method and event (a session's, or the profile's) with its models: read by ws.py
and scripts/gen_contracts.py."""

from pydantic import BaseModel

from atlas.api.contracts.apple_mail import (
    MailAccountsParams,
    MailAccountsResult,
    MailDraftParams,
    MailDraftResult,
    MailReadParams,
    MailReadResult,
    MailSearchParams,
    MailSearchResult,
)
from atlas.api.contracts.approvals import ApprovalRequestPayload, ApprovalUpdatePayload
from atlas.api.contracts.cloud_secrets import SecretRequestPayload
from atlas.api.contracts.coding_jobs import CodingJobCardPayload
from atlas.api.contracts.coding_tool_setup import CodingToolsReadParams, CodingToolsReadResult
from atlas.api.contracts.compose import QuestionsAskedPayload
from atlas.api.contracts.computer import ComputerUpdatePayload, ScreenRequestedPayload
from atlas.api.contracts.connect_cards import ConnectCardPayload
from atlas.api.contracts.connections import ConnectionsChangedPayload
from atlas.api.contracts.device import (
    FilesChangedParams,
    FilesChangedResult,
    FilesFetchParams,
    FilesFetchResult,
    FilesPresentParams,
    FilesPresentResult,
    FilesScopeParams,
    FilesScopeResult,
    ImessageActivityParams,
    ImessageActivityResult,
    ImessageAttachmentParams,
    ImessageAttachmentResult,
    ImessageChatsParams,
    ImessageChatsResult,
    ImessageReadParams,
    ImessageReadResult,
    ImessageSearchParams,
    ImessageSearchResult,
    ImessageSendParams,
    ImessageSendResult,
    ImessageStageParams,
    ImessageStageResult,
    NotesAppendParams,
    NotesAppendResult,
    NotesCreateParams,
    NotesCreateResult,
    NotesReadParams,
    NotesReadResult,
    NotesSearchParams,
    NotesSearchResult,
)
from atlas.api.contracts.events import (
    MessageCompletePayload,
    MessageCorrectionPayload,
    MessageDeltaPayload,
    MessagePostedPayload,
    MessageReactionPayload,
    MessageRetractPayload,
    MessageSentDeltaPayload,
    MessageSentPayload,
    MessageSentRetractPayload,
    ReasoningThoughtPayload,
    StatusLineClearedPayload,
    StatusLineSetPayload,
    StatusUpdatePayload,
    ToolCompletePayload,
    ToolStartPayload,
    ToolWaitingPayload,
)
from atlas.api.contracts.financial import FinancialChangedPayload
from atlas.api.contracts.info_cards import InfoCardsShownPayload
from atlas.api.contracts.mac_apps import (
    AppActed,
    AppsActionParams,
    AppsClickParams,
    AppsDragParams,
    AppsKeyParams,
    AppsListParams,
    AppsListResult,
    AppsMoveParams,
    AppsPermissionsParams,
    AppsPermissionsResult,
    AppsResolveParams,
    AppsResolveResult,
    AppsScreenshotParams,
    AppsScreenshotResult,
    AppsScrollParams,
    AppsSetValueParams,
    AppsStateParams,
    AppsStateResult,
    AppsTypeParams,
    AppsWaitParams,
    AppsWaitResult,
)
from atlas.api.contracts.mac_coding_jobs import (
    CodingCheckParams,
    CodingCheckResult,
    CodingDiffParams,
    CodingDiffResult,
    CodingDumpParams,
    CodingDumpResult,
    CodingJobOnTheMac,
    CodingOpenFolderParams,
    CodingOpenFolderResult,
    CodingPullRequestParams,
    CodingPullRequestResult,
    CodingRemoveParams,
    CodingRemoveResult,
    CodingReplyParams,
    CodingStartParams,
    CodingStatusParams,
    CodingStopParams,
    CodingTranscriptParams,
    CodingTranscriptResult,
)
from atlas.api.contracts.mac_commands import (
    CommandsCheckParams,
    CommandsJobResult,
    CommandsRunParams,
    CommandsRunResult,
    CommandsShellParams,
    CommandsShellResult,
    CommandsStopParams,
)
from atlas.api.contracts.mac_contacts import ContactsFindParams, ContactsFindResult
from atlas.api.contracts.mac_files import (
    FilesChangeParams,
    FilesChangeResult,
    FilesListParams,
    FilesListResult,
    FilesOpenParams,
    FilesOpenResult,
    FilesPatchParams,
    FilesPatchResult,
    FilesReadParams,
    FilesReadResult,
    FilesSearchParams,
    FilesSearchResult,
    FilesWriteParams,
    FilesWriteResult,
)
from atlas.api.contracts.mcp_apps import McpAppCardPayload
from atlas.api.contracts.model_setup_cards import ModelSetupCardPayload
from atlas.api.contracts.obsidian import (
    ObsidianReadParams,
    ObsidianReadResult,
    ObsidianSearchParams,
    ObsidianSearchResult,
    ObsidianWriteParams,
    ObsidianWriteResult,
)
from atlas.api.contracts.page_changes import PagesChangedPayload
from atlas.api.contracts.project_folders import CodingProjectsParams, CodingProjectsResult
from atlas.api.contracts.registry_types import EventContract as EventContract
from atlas.api.contracts.registry_types import MethodContract as MethodContract
from atlas.api.contracts.registry_types import by_name
from atlas.api.contracts.rolodex_pages import RolodexChangedPayload
from atlas.api.contracts.routines import RoutinesChangedPayload
from atlas.api.contracts.saved_logins import SavedLoginRowPayload
from atlas.api.contracts.screen_control import SCREEN_DEVICE_METHODS
from atlas.api.contracts.secure_forms import SecureFormPayload
from atlas.api.contracts.stored_sessions import (
    SessionTitlePayload,
)
from atlas.api.contracts.turns import TurnStatePayload

EVENTS: dict[str, EventContract] = {
    "message.delta": EventContract(
        MessageDeltaPayload,
        "The next piece of the reply's text; never from a chat's run, which talks only in"
        " message.sent.",
    ),
    "message.sent_delta": EventContract(
        MessageSentDeltaPayload,
        "The next streamed piece of a SendToUser text call while the model is still writing it.",
    ),
    "message.sent_retract": EventContract(
        MessageSentRetractPayload,
        "Drop an in-progress streamed SendToUser bubble (cancelled, failed, or non-text send).",
    ),
    "message.sent": EventContract(
        MessageSentPayload,
        "A message Atlas sent the user (SendToUser), whole. A chat's run sends its clients only"
        " these, its cards and its ending: its tool, reasoning and streamed-text events stay in"
        " its Trace.",
    ),
    "info_cards.shown": EventContract(
        InfoCardsShownPayload,
        "A quiet chat's ShowInfoCards call, or a message listing their ids, showed these cards"
        " under its reply.",
    ),
    "message.reaction": EventContract(
        MessageReactionPayload,
        "Atlas reacted to one of the user's messages with an emoji (ReactToMessage), or took its"
        " reaction off; session.history's user message carries it as `reaction`.",
    ),
    "status_line.set": EventContract(
        StatusLineSetPayload,
        "The Status line beside the orb says what Atlas is doing, written automatically for the"
        " request and current work or else the phrase for the step it runs.",
    ),
    "status_line.cleared": EventContract(
        StatusLineClearedPayload,
        "The Status line says nothing: plain work, which the moving orb says alone, or the run"
        " ended (sent just before its message.complete).",
    ),
    "message.retract": EventContract(
        MessageRetractPayload,
        "The reply's last words are taken back from the end of the words since its last step: the"
        " model call that wrote them was given up (asked again at once, or tried later).",
    ),
    "tool.start": EventContract(
        ToolStartPayload,
        "A tool call is about to run, or a stop kept it from running and its tool.complete"
        " follows at once.",
    ),
    "tool.waiting": EventContract(
        ToolWaitingPayload,
        "A tool step is waiting on a busy provider before trying it again (the provider, why and"
        " about how long), or no longer is (wait null). Every wait ends before its step's"
        " tool.complete; waits are live only, never in session.history.",
    ),
    "tool.complete": EventContract(
        ToolCompletePayload, "A tool call finished: whether it worked and what happened."
    ),
    "reasoning.thought": EventContract(
        ReasoningThoughtPayload,
        "What Atlas is thinking about before its next step, in a short line; live only, never in"
        " session.history.",
    ),
    "message.correction": EventContract(
        MessageCorrectionPayload,
        "The run took in a message the user sent while it worked; the reply goes on with it.",
    ),
    "status.update": EventContract(
        StatusUpdatePayload,
        "A passing status line: the session's earlier conversation is being compacted before the"
        " run's next model call, then it is done.",
    ),
    "message.complete": EventContract(
        MessageCompletePayload,
        "The run ended: its answer and how it ended (complete, error, or interrupted by a stop).",
    ),
    "message.posted": EventContract(
        MessagePostedPayload,
        "Atlas said something in the session by itself, with no run (what a routine the user"
        " asked for there found); read its history again to show it.",
    ),
    "approval.request": EventContract(
        ApprovalRequestPayload,
        "A tool step proposed something that waits for the user's yes: the card follows that"
        " step's tool.complete. Every client gets it, attached to the session or not.",
    ),
    "approval.update": EventContract(
        ApprovalUpdatePayload,
        "An approval card changed: dismissed, sending, then sent, failed or unknown, or the Grow,"
        " Save or Answer its work chose once Atlas chose one. Every client gets it, attached to"
        " the session or not.",
    ),
    "questions.asked": EventContract(
        QuestionsAskedPayload,
        "Atlas asked the user: the questions of its question step (a chat's SendToUser widget,"
        " in the widget's shape; AskUserQuestion elsewhere), right after that step's"
        " tool.complete; the run ends next and the user's answer is their next message.",
    ),
    "connect.card": EventContract(
        ConnectCardPayload,
        "Atlas asked the user to connect a connector (right after its AskToConnect step's"
        " tool.complete; the run ends next), or that Connect card settled: connected, or Not now."
        " Either settling is the user's reply, and a run carrying the chat on follows.",
    ),
    "model_setup.card": EventContract(
        ModelSetupCardPayload,
        "Atlas asked the user to configure an image, video or audio model (right after the step's"
        " tool.complete; the run ends next), or that card settled: configured, or Not now. Either"
        " settling is the user's reply, and a run carrying the chat on follows.",
    ),
    "mcp_app.card": EventContract(
        McpAppCardPayload,
        "A custom or hosted MCP step answered with its MCP App (right after that step's"
        " tool.complete): the card the chat shows under the reply, sealed.",
    ),
    "secure_form.card": EventContract(
        SecureFormPayload,
        "Atlas asked the user for a Secure Form (right after its RequestUserForm step's"
        " tool.complete; the run ends next), or that form settled: filled, declined, done on the"
        " screen, or its work ended.",
    ),
    "saved_login.card": EventContract(
        SavedLoginRowPayload,
        "A saved-login row changed: a login from the Vault or a password manager started filling"
        " or settled, filled or failed, during its browser_fill or password_manager step; or a"
        " Vault login asked before filling a website it isn't saved for (its run ends next), or"
        " that ask settled: allowed, not allowed, or its work ended.",
    ),
    "coding_job.card": EventContract(
        CodingJobCardPayload,
        "A coding job started (during its CodingAgent launch step) or moved on: working, ended"
        " (done, failed, outcome unknown) or stopped. The card the chat shows under that reply,"
        " beside Atlas's message; it asks nothing.",
    ),
    "secret_request.card": EventContract(
        SecretRequestPayload,
        "Atlas asked the user for a secret for the cloud computer's commands (right after its"
        " request_secret step's tool.complete; the run ends next), or that card settled: saved,"
        " declined, or its work ended. Never a value.",
    ),
    "screen.requested": EventContract(
        ScreenRequestedPayload,
        "A quiet chat's Take over request, without the underlying tool step.",
    ),
    "computer.update": EventContract(
        ComputerUpdatePayload,
        "What the user's cloud computer is doing for this session: starting up, waiting for another"
        " session to finish with its browser, or using it on the page named.",
    ),
    "session.title": EventContract(
        SessionTitlePayload,
        "The session has a new title: the model's, seconds after a message while the session has"
        " none, or the user's rename. Every client gets it, whether or not it has the session"
        " open.",
    ),
}


# What the engine may ask a Device over the device line (WS /device), each with its params and the
# result its answer carries.
DEVICE_METHODS = by_name(
    MethodContract(
        "obsidian.search",
        ObsidianSearchParams,
        ObsidianSearchResult,
        "Find Markdown notes in the selected vault on demand, with a cursor.",
    ),
    MethodContract(
        "obsidian.read",
        ObsidianReadParams,
        ObsidianReadResult,
        "Read one note and its fingerprint from the selected vault.",
    ),
    MethodContract(
        "obsidian.write",
        ObsidianWriteParams,
        ObsidianWriteResult,
        "Create, append or edit in the same vault; edits require the read fingerprint.",
    ),
    MethodContract(
        "notes.search",
        NotesSearchParams,
        NotesSearchResult,
        "Find notes in Apple Notes whose title or words hold every word of the query, newest"
        " first, in every account and folder.",
    ),
    MethodContract(
        "notes.read",
        NotesReadParams,
        NotesReadResult,
        "Read one note's plain words by its id.",
    ),
    MethodContract(
        "notes.create",
        NotesCreateParams,
        NotesCreateResult,
        "Make a new note of plain words, in a folder named or Notes' default folder.",
    ),
    MethodContract(
        "notes.append",
        NotesAppendParams,
        NotesAppendResult,
        "Add plain words to the end of a note, never rewriting what is there; refused for a note"
        " holding anything a rewrite would lose (attachments, tables, checklists). With"
        " private_only, a note others can or may see is left alone and the answer says so.",
    ),
    MethodContract(
        "imessage.search",
        ImessageSearchParams,
        ImessageSearchResult,
        "Find texts in Messages, iMessage and SMS alike, holding every word of the query and/or"
        " with a person, newest first, within a time window.",
    ),
    MethodContract(
        "imessage.read",
        ImessageReadParams,
        ImessageReadResult,
        "Read one conversation's texts before a time, newest first: by its id, or the user's"
        " one-to-one with a person.",
    ),
    MethodContract(
        "imessage.send",
        ImessageSendParams,
        ImessageSendResult,
        "Send a text from Messages as the user, into a conversation or to a handle, the words"
        " then each staged file, each file confirmed by its outgoing row in Messages' database;"
        " only ever asked for an approved card.",
    ),
    MethodContract(
        "imessage.stage",
        ImessageStageParams,
        ImessageStageResult,
        "Write a file a text will carry a chunk at a time into Atlas's own folder in Messages'"
        " attachments, whole with its last chunk; only ever asked for an approved card.",
    ),
    MethodContract(
        "imessage.attachment",
        ImessageAttachmentParams,
        ImessageAttachmentResult,
        "Read a file a text carries, a chunk at a time, from Messages' own folder; a HEIC"
        " picture as a JPEG.",
    ),
    MethodContract(
        "imessage.chats",
        ImessageChatsParams,
        ImessageChatsResult,
        "List the user's conversations in Messages newest first, or find them by name or person.",
    ),
    MethodContract(
        "imessage.activity",
        ImessageActivityParams,
        ImessageActivityResult,
        "Count each conversation's texts in a window, the busiest-lately first.",
    ),
    MethodContract(
        "contacts.find",
        ContactsFindParams,
        ContactsFindResult,
        "Find people in the Mac's own Contacts by name, number or email.",
    ),
    MethodContract(
        "mail.accounts",
        MailAccountsParams,
        MailAccountsResult,
        "List the accounts set up in Mail.app.",
    ),
    MethodContract(
        "mail.search",
        MailSearchParams,
        MailSearchResult,
        "Find recent messages in Mail.app by subject or sender, newest first, none marked read.",
    ),
    MethodContract(
        "mail.read",
        MailReadParams,
        MailReadResult,
        "Read one message in Mail.app without marking it read.",
    ),
    MethodContract(
        "mail.draft",
        MailDraftParams,
        MailDraftResult,
        "Save a new message or a reply in Mail.app's Drafts, never sending it.",
    ),
    MethodContract(
        "files.scope",
        FilesScopeParams,
        FilesScopeResult,
        "Check whether a selected file or folder is inside the current enabled background"
        " file reach, without widening its switches or enumerating content.",
    ),
    MethodContract(
        "files.changed",
        FilesChangedParams,
        FilesChangedResult,
        "List the files in the Mac's folders switched on for Atlas whose contents changed in a"
        " window, newest first, a page at a time, each with its size, time, page count when known"
        " and fingerprint; only files that pass Filter 1.",
    ),
    MethodContract(
        "files.present",
        FilesPresentParams,
        FilesPresentResult,
        "Say whether each listed file is still at its path, moved (found again by size and"
        " fingerprint) or gone.",
    ),
    MethodContract(
        "files.fetch",
        FilesFetchParams,
        FilesFetchResult,
        "Send up to 1 MiB of a listed file's contents from an offset, base64; refused when the"
        " file no longer matches its fingerprint.",
    ),
    MethodContract(
        "files.search",
        FilesSearchParams,
        FilesSearchResult,
        "Find files anywhere on the Mac with Spotlight by words in them and/or their name, newest"
        " changed first, narrowed by kind, folder and when they changed; a walk over names where"
        " Spotlight can't help. Never where passwords and sign-ins are kept.",
    ),
    MethodContract(
        "files.list",
        FilesListParams,
        FilesListResult,
        "List one folder anywhere on the Mac, folders first, with how many entries were left out.",
    ),
    MethodContract(
        "files.read",
        FilesReadParams,
        FilesReadResult,
        "Send up to 1 MiB of any file the user may reach on the Mac from an offset, base64, with"
        " its fingerprint; a later chunk is refused once the file changed. A file only in iCloud is"
        " downloaded first.",
    ),
    MethodContract(
        "files.open",
        FilesOpenParams,
        FilesOpenResult,
        "Open a file or folder on the user's screen, in its own app or shown in Finder.",
    ),
    MethodContract(
        "files.change",
        FilesChangeParams,
        FilesChangeResult,
        "Rename, move, copy or trash one file or folder on the Mac, or make a folder; a name taken"
        " is refused unless replacing, and then what was there goes to the Trash first.",
    ),
    MethodContract(
        "files.write",
        FilesWriteParams,
        FilesWriteResult,
        "Save a new file on the Mac a chunk at a time, in place once whole; a name taken gets a"
        " number unless replacing, and then what was there goes to the Trash first.",
    ),
    MethodContract(
        "files.patch",
        FilesPatchParams,
        FilesPatchResult,
        "Replace exact text in a plain-text file on the user's computer, putting a backup copy in"
        " the Trash before committing the updated file.",
    ),
    MethodContract(
        "coding_tools.read",
        CodingToolsReadParams,
        CodingToolsReadResult,
        "Read a bounded summary of the user's Claude Code or Codex setup on the Mac: connector,"
        " plugin, skill and command names and recent prompts, shortened, with no secret, link,"
        " path or email.",
    ),
    MethodContract(
        "commands.run",
        CommandsRunParams,
        CommandsRunResult,
        "Run one command on the Mac inside a sealed box: it reads anything but where passwords and"
        " sign-ins are kept, writes only its own scratch folder, and has no network, no other apps"
        " and no macOS services that change the Mac.",
    ),
    MethodContract(
        "commands.shell",
        CommandsShellParams,
        CommandsShellResult,
        "Run one command as the user, which may change the computer: zsh as a login shell on a"
        " Mac, PowerShell on Windows, in the folder named (the home folder by default); in the"
        " foreground until it ends or its seconds pass, or in the background as a job.",
    ),
    MethodContract(
        "commands.check",
        CommandsCheckParams,
        CommandsJobResult,
        "A background job's output so far, waiting up to its seconds for its pattern or its end.",
    ),
    MethodContract(
        "commands.stop",
        CommandsStopParams,
        CommandsJobResult,
        "Stop a background job and everything it started; its output so far.",
    ),
    MethodContract(
        "coding.start",
        CodingStartParams,
        CodingJobOnTheMac,
        "Start a coding job on the Mac in its own Atlas folder: the repository cloned there with"
        " the user's GitHub sign-in, the coding agent run as one long-running job, its Work branch"
        " pushed and its pull request opened with that sign-in when it's done.",
    ),
    MethodContract(
        "coding.reply",
        CodingReplyParams,
        CodingJobOnTheMac,
        "Send a coding job on the Mac more work as `mode` says: at its coding agent's next step"
        " (steer), after its current reply (queue), or ending its turn first (interrupt).",
    ),
    MethodContract(
        "coding.stop",
        CodingStopParams,
        CodingJobOnTheMac,
        "End a coding job on the Mac, killing its coding agent's whole process group.",
    ),
    MethodContract(
        "coding.status",
        CodingStatusParams,
        CodingJobOnTheMac,
        "Say how a coding job on the Mac stands: while it works, its change counts and the"
        " screenshots and recordings it saved so far; once its turn ended, how it ended.",
    ),
    MethodContract(
        "coding.dump",
        CodingDumpParams,
        CodingDumpResult,
        "Write a coding job's full transcript to a file in its folder on the Mac.",
    ),
    MethodContract(
        "coding.transcript",
        CodingTranscriptParams,
        CodingTranscriptResult,
        "Answer a coding job's messages and steps on the Mac as they stand, for its view: the"
        " newest kept, as the cloud computer's transcript answers them.",
    ),
    MethodContract(
        "coding.remove",
        CodingRemoveParams,
        CodingRemoveResult,
        "Remove a coding job's folder on the Mac, a job still working stopped first: its record"
        " and its repository, or its side copy of a Project folder, whose git is told it is gone;"
        " its Work branch stays in the project.",
    ),
    MethodContract(
        "coding.projects",
        CodingProjectsParams,
        CodingProjectsResult,
        "List the Project folders in the user's home folder on the Mac: each git project's name,"
        " path, current branch and the GitHub repository its origin names, found by a bounded"
        " walk that reads git's files as text and never runs git.",
    ),
    MethodContract(
        "coding.pull_request",
        CodingPullRequestParams,
        CodingPullRequestResult,
        "Read a coding job's pull request on the Mac with the user's own gh, outside the job's"
        " box: its state, comments, reviews, comments on lines and failed checks, as plain words"
        " with no sign-in in them.",
    ),
    MethodContract(
        "coding.artifact",
        FilesReadParams,
        FilesReadResult,
        "Send up to 1 MiB of a screenshot or recording a coding job on a computer with no Files"
        " (Linux) saved in its repository's atlas-artifacts/, as files.read sends a file; anything"
        " else, a link the job made included, is refused as not found.",
    ),
    MethodContract(
        "coding.check",
        CodingCheckParams,
        CodingCheckResult,
        "Check which coding harness commands are installed on the user's computer.",
    ),
    MethodContract(
        "coding.diff",
        CodingDiffParams,
        CodingDiffResult,
        "Read the changed files and bounded unified diff of a local coding job.",
    ),
    MethodContract(
        "coding.open_folder",
        CodingOpenFolderParams,
        CodingOpenFolderResult,
        "Open a local coding job's repository folder in the user's file manager.",
    ),
    MethodContract(
        "apps.list",
        AppsListParams,
        AppsListResult,
        "List the apps with a Dock icon running now.",
    ),
    MethodContract(
        "apps.resolve",
        AppsResolveParams,
        AppsResolveResult,
        "Find one app by its name or bundle id; with launch, open it when installed.",
    ),
    MethodContract(
        "apps.permissions",
        AppsPermissionsParams,
        AppsPermissionsResult,
        "Say whether Accessibility and Screen Recording let Atlas drive and see apps here.",
    ),
    MethodContract(
        "apps.state",
        AppsStateParams,
        AppsStateResult,
        "Read a window's accessibility tree as a new snapshot whose element ids aim actions.",
    ),
    MethodContract(
        "apps.screenshot",
        AppsScreenshotParams,
        AppsScreenshotResult,
        "Take a picture of one window of the app on the 1280×800 canvas.",
    ),
    MethodContract(
        "apps.click",
        AppsClickParams,
        AppActed,
        "Click an element or a canvas point in the app.",
    ),
    MethodContract(
        "apps.drag",
        AppsDragParams,
        AppActed,
        "Drag from one canvas point to another in the app.",
    ),
    MethodContract(
        "apps.move",
        AppsMoveParams,
        AppActed,
        "Move the app's pointer over an element or a point, to hover.",
    ),
    MethodContract(
        "apps.scroll",
        AppsScrollParams,
        AppActed,
        "Scroll the area at an element or a point of the app.",
    ),
    MethodContract(
        "apps.key",
        AppsKeyParams,
        AppActed,
        "Press a key, with modifiers, in the app.",
    ),
    MethodContract(
        "apps.type",
        AppsTypeParams,
        AppActed,
        "Insert words into a field of the app, and read them back.",
    ),
    MethodContract(
        "apps.set_value",
        AppsSetValueParams,
        AppActed,
        "Replace an element's whole value, and read it back.",
    ),
    MethodContract(
        "apps.action",
        AppsActionParams,
        AppActed,
        "Do one of the actions an element lists, such as AXPress.",
    ),
    MethodContract(
        "apps.wait",
        AppsWaitParams,
        AppsWaitResult,
        "Pause up to three seconds before the next ask.",
    ),
    *SCREEN_DEVICE_METHODS,
)


# Events about the user's profile as a whole, not a session, never numbered or replayed:
# each is sent to the clients it concerns (ProfileEventFrame).
PROFILE_EVENTS: dict[str, EventContract] = {
    "connections.changed": EventContract(
        ConnectionsChangedPayload,
        "The user's connections changed, whoever changed them (a sign-in finished in the browser,"
        " a reconnect, a removal, Atlas finding one needs reconnecting): sent to every client"
        " within seconds, so pages resting on them (Connectors, Calendar) read again.",
    ),
    "financial.changed": EventContract(
        FinancialChangedPayload,
        "Canonical financial cards and Home totals changed; reread after commit.",
    ),
    "pages.changed": EventContract(
        PagesChangedPayload,
        "What the named pages show changed, whoever changed it: sent to every client within"
        " about a second, and first on connecting naming every page the engine follows, so a"
        " client reads those once and then only when told (an engine from before it never sends"
        " it, and its clients keep asking).",
    ),
    "rolodex.changed": EventContract(
        RolodexChangedPayload,
        "The Rolodex changed, whoever changed it (the worker's reading, an email Atlas sent, the"
        " user): sent to every client that has read it on this socket (rolodex.list,"
        " rolodex.find, person.get, company.get or reach.list), within seconds, so"
        " open pages read it again; after the answer to the change that caused it.",
    ),
    "routines.changed": EventContract(
        RoutinesChangedPayload,
        "The user's routines changed, whoever changed them (a save, a switch, a fix, a run of one"
        " starting or ending, Atlas finding one stuck): sent to every client within seconds, so"
        " an open Routines page reads again.",
    ),
    "turn.state": EventContract(
        TurnStatePayload,
        "One chat's turn state: what its newest turn is doing now (idle and how it ended, working,"
        " stopping, held, or waiting on the user and for what), built from its task, its run and"
        " its cards. Sent to the clients following the chat whenever it changes, again while the"
        " turn is at work, and afresh after each session.resume and session.events.since answer;"
        " a snapshot, never numbered or replayed.",
    ),
}


def event_name(payload: BaseModel) -> str:
    """The event a payload is sent as."""
    events = {**EVENTS, **PROFILE_EVENTS}
    return next(name for name, event in events.items() if isinstance(payload, event.payload))
