"""Approvals over /ws: the waiting cards, their decisions and what a card carries (its picture,
original, thread and files)."""

from atlas.api.contracts.approval_email import (
    ApprovalOriginalParams,
    ApprovalOriginalResult,
    ApprovalThreadParams,
    ApprovalThreadResult,
    CardFileParams,
    CardFileReadParams,
    CardFileReadResult,
)
from atlas.api.contracts.approvals import (
    ApprovalDecideParams,
    ApprovalDecideResult,
    ApprovalListParams,
    ApprovalListResult,
    ApprovalPictureParams,
    ApprovalPictureResult,
)
from atlas.api.contracts.artifacts import ArtifactSheetsResult, ArtifactTextResult
from atlas.api.contracts.card_decisions import CardDecisionStatusParams, CardDecisionStatusResult
from atlas.api.contracts.card_groups import ApprovalDecideAllParams, ApprovalDecideAllResult
from atlas.api.contracts.message_files import FilePictureResult
from atlas.api.contracts.registry_types import MethodContract

APPROVAL_LIST = MethodContract(
    "approval.list",
    ApprovalListParams,
    ApprovalListResult,
    "Every approval card waiting for the user's decision, whichever session proposed it (a"
    " chat, a Compose press), newest first: the Approvals page. Cards proposed and changed"
    " later reach every client as approval.request and approval.update.",
)
APPROVAL_DECISION_STATUS = MethodContract(
    "approval.decision_status",
    CardDecisionStatusParams,
    CardDecisionStatusResult,
    "Read the current card for an accepted decision identity; null when none is recorded."
    " Never admits, repeats or retries an external action.",
)
APPROVAL_DECIDE = MethodContract(
    "approval.decide",
    ApprovalDecideParams,
    ApprovalDecideResult,
    "The user's decision on an approval card: approve (with their edits, if any), not_now"
    " (set aside until the next 8am in their time zone, still waiting for their yes) or"
    " dismiss, pressed or spoken (`by`, kept with the card). A yes answers with the card"
    " sending,"
    " and its outcome follows as approval.update; a card is done at most once, so a second"
    " decision is refused (already decided). A spoken approve on a click-only card is"
    " refused (needs a click) and changes nothing. An approve or try_again on a card with a"
    " `charge` needs `passkey`, the signature over a `passkey.begin` challenge for it, else"
    " it is refused (needs a passkey) and changes nothing; only a pressed one ever pays. An"
    " unknown card, or an edit the card doesn't allow, is refused (invalid params).",
)
APPROVAL_DECIDE_ALL = MethodContract(
    "approval.decide_all",
    ApprovalDecideAllParams,
    ApprovalDecideAllResult,
    "The user's press on a card group's Allow all (Send all) or Deny all (Dismiss all): each"
    " card still waiting in the first card's group is decided as approval.decide decides a"
    " pressed one, in the order given, each checked as any yes is. A card no longer in that group,"
    " or whose own decision is refused, is left as it was and named with why. Only a press:"
    " the params take no `by`, so a spoken approve all is refused (invalid params). A first"
    " card that keeps a card of its own (no group) is refused and changes nothing.",
)
APPROVAL_CARD_FILE = MethodContract(
    "approval.card_file",
    CardFileReadParams,
    CardFileReadResult,
    "A chunk of a card's file (an email's attachment, a Slack message's or a text's file),"
    " fetched as it would be to send. A card or file that isn't there, or a file that can't"
    " be fetched, is refused (invalid params).",
)
APPROVAL_CARD_FILE_TEXT = MethodContract(
    "approval.card_file_text",
    CardFileParams,
    ArtifactTextResult,
    "A card's file as its words, read as data, fetched as it would be to send: a Word or"
    " PowerPoint file, a notebook or an email file. Refused (invalid params) as"
    " approval.card_file is, and for a file with no words Atlas can read.",
)
APPROVAL_CARD_FILE_SHEETS = MethodContract(
    "approval.card_file_sheets",
    CardFileParams,
    ArtifactSheetsResult,
    "A workbook a card sends as its sheets, cut to the side pane's grid, fetched as it would"
    " be to send. Refused (invalid params) as approval.card_file is, and for a file that"
    " isn't a readable workbook.",
)
APPROVAL_CARD_FILE_PICTURE = MethodContract(
    "approval.card_file_picture",
    CardFileParams,
    FilePictureResult,
    "A picture a card sends as the engine draws it for the side pane (the desktop can't draw"
    " an iPhone's HEIC or a TIFF), fetched as it would be to send. Refused (invalid params)"
    " as approval.card_file is, and for a file Atlas can't open as a picture.",
)
APPROVAL_ORIGINAL = MethodContract(
    "approval.original",
    ApprovalOriginalParams,
    ApprovalOriginalResult,
    "A message of a reply card's thread (the one it answers unless named), whole, read from"
    " the user's mailbox. A card that isn't a reply, or whose email can't be read, is refused"
    " (invalid params).",
)
APPROVAL_THREAD = MethodContract(
    "approval.thread",
    ApprovalThreadParams,
    ApprovalThreadResult,
    "Each message of a reply card's thread, oldest first, read from the user's mailbox. A card"
    " that isn't a reply, or whose thread can't be read, is refused (invalid params).",
)
APPROVAL_PICTURE = MethodContract(
    "approval.picture",
    ApprovalPictureParams,
    ApprovalPictureResult,
    "A browser.send card's picture of the page Atlas filled. A card without one, or an"
    " unknown card, is refused (invalid params).",
)

APPROVAL_METHODS = (
    APPROVAL_LIST,
    APPROVAL_DECISION_STATUS,
    APPROVAL_DECIDE,
    APPROVAL_DECIDE_ALL,
    APPROVAL_CARD_FILE,
    APPROVAL_CARD_FILE_TEXT,
    APPROVAL_CARD_FILE_SHEETS,
    APPROVAL_CARD_FILE_PICTURE,
    APPROVAL_ORIGINAL,
    APPROVAL_THREAD,
    APPROVAL_PICTURE,
)
