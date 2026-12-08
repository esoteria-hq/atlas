"""The Rolodex's pages on the WebSocket: RPC descriptors."""

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.rolodex_csv import RolodexUploadCsvParams, RolodexUploadCsvResult
from atlas.api.contracts.rolodex_pages import (
    RolodexCreateParams,
    RolodexCreateResult,
    RolodexHistoryParams,
    RolodexHistoryResult,
    RolodexMergeParams,
    RolodexMergeResult,
    RolodexPageParams,
    RolodexPageResult,
    RolodexPagesParams,
    RolodexPagesResult,
    RolodexSourceParams,
    RolodexSourceResult,
    RolodexUndoParams,
    RolodexUndoResult,
)

ROLODEX_PAGES = MethodContract(
    "rolodex.pages",
    RolodexPagesParams,
    RolodexPagesResult,
    "A screen of the Rolodex's pages from their top blocks: `limit` (1 to 200) of one list's"
    " rows past `skip` in its order, or those holding every word (best first), or the people"
    " a calendar's guests are; each with the lists it shows on, every list's count, the first"
    " `reach` of Within reach, and how far the first fill has got. The client follows"
    " rolodex.changed from then on.",
)
ROLODEX_PAGE = MethodContract(
    "rolodex.page",
    RolodexPageParams,
    RolodexPageResult,
    "One page whole, by its path or a handle on it (an email address or phone): what its top"
    " block holds, the markdown Atlas wrote below it, and the pages it links to and that link"
    " to it. Null when no page is there; a path that is no page's is refused (invalid"
    " params).",
)
ROLODEX_SOURCE = MethodContract(
    "rolodex.source",
    RolodexSourceParams,
    RolodexSourceResult,
    "One source note's markdown (raw/…): what Atlas used of an email, meeting, document or"
    " message. Null when there is none.",
)
ROLODEX_HISTORY = MethodContract(
    "rolodex.history",
    RolodexHistoryParams,
    RolodexHistoryResult,
    "The Rolodex's changes, newest first, or one file's: who made each (Atlas or the user),"
    " why, when and which files; `limit` of them (1 to 200) after the newest `skip`.",
)
ROLODEX_UNDO = MethodContract(
    "rolodex.undo",
    RolodexUndoParams,
    RolodexUndoResult,
    "The user undoes a change: every file it changed is put back, as a change of the user's."
    " Refused (invalid params) when a later change touched the same files, or for a change"
    " History doesn't hold. rolodex.changed follows the answer.",
)
ROLODEX_UPLOAD_CSV = MethodContract(
    "rolodex.upload_csv",
    RolodexUploadCsvParams,
    RolodexUploadCsvResult,
    "A CSV export from any CRM, as text with its header row (up to 5 MB): kept for a"
    " Rolodex reading, which starts as soon as none is at work and writes the people,"
    " companies and deals it names onto pages. Answers how many rows it holds. An empty or"
    " too large file is refused (invalid params, in the user's words).",
)
ROLODEX_CREATE = MethodContract(
    "rolodex.create",
    RolodexCreateParams,
    RolodexCreateResult,
    "Create a person or company page directly in the Rolodex with validated frontmatter.",
)
ROLODEX_MERGE = MethodContract(
    "rolodex.merge",
    RolodexMergeParams,
    RolodexMergeResult,
    "Merge a duplicate Rolodex page into the kept page atomically, rewriting incoming links.",
)

ROLODEX_PAGES_METHODS = (
    ROLODEX_PAGES,
    ROLODEX_PAGE,
    ROLODEX_SOURCE,
    ROLODEX_HISTORY,
    ROLODEX_UNDO,
    ROLODEX_UPLOAD_CSV,
    ROLODEX_CREATE,
    ROLODEX_MERGE,
)
