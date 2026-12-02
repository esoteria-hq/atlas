# Downloads, uploads and file retrieval

Task downloads and their observer, attachment copies (with MoveInHistory and WaitForPage beside them), constrained file retrieval (`browser_resources.py`) and Chrome's File System Access pickers. Moved from `cloud_computer/AGENTS.md`.

Task download updates identify completed downloads by the path Atlas names them (`downloads/…` or
`~/downloads/…`) and verified regular-file bytes. Browser downloads use Chrome's GUID names until
completion, then exclusive descriptor-based
links assign human filenames without overwriting another download. A separately owned CDP
observer retains transfer progress and interrupted outcomes across browser calls without replacing
SDK protocol handlers. `browser_downloads.py` owns translation; completion does not mean the
contents are correct or published. Status reads do not allocate a new browser session.

Attachment copies remain immutable until Chrome closes: sites may retain File objects even after
an input is cleared, and may read them only on a later Submit. Retention is capped at100MB per
browser lifetime and cleaned after Chrome shutdown. Staging consumes the original upload action
deadline; cancellation drains the owned copy before cleanup, and a file refusal keeps its typed
HTTP response. Later edits to source files cannot change
an already selected version. Only a successfully started fresh Chrome reclaims abandoned copies
from a crashed predecessor; failed profile acquisition and CDP reconnect never remove live
selections. Startup drains this filesystem cleanup through cancellation before replacement.
`MoveInHistory` deliberately performs forward/refresh and
invalidates observed references; it is never an implicit retry of an uncertain submission.
`WaitForPage` uses a finite budget within the existing action deadline and returns matched,
timed_out and loading plus a fresh protected page. Text covers main-document/open-root visible
text (bounded20000 nodes/200000 chars; frames explicitly omitted); states refer to an original
connected observed node. A changed document refuses; waits never reload or send input.

`browser_downloads.py` owns a separate read/observation CDP connection for transfer events;
it never replaces the SDK's single-handler protocol listeners. Selected task/control authority
fences new observations and every transfer's original execution; private Take over downloads
are excluded, and Chrome's bytes for any transfer no row will finish (Take over's, one past
the 50-row capacity, one whose ownership changed) are removed by GUID as Chrome finishes or
cancels it, since commands can read the downloads folder. The pinned SDK click implementation keeps its guards and dispatches once, but
it no longer waits for a download to start, and its download-completion wait is capped at 0.25
seconds; the action's settling waits for a download that began during the action, up to its own
limit (`browser_settle.py`). Pending transfers return
status rather than exhausting the action deadline. `browser_download_files.py` assigns
exclusive UTF8-byte-bounded filenames from Chrome GUIDs and checks retained regular-file
metadata without loading50MB of bytes. File-transfer limits remain unchanged.
`/downloads/status` reads at most50 private retained receipts (omissions explicit), with artifact
ownership validation and no browser allocation or execution claim. Failed/unknown/progressing
states never expose a completed file. Startup marks unfinished receipts unknown. Shutdown
joins finalization and closes the observer through cancellation-safe resource cleanup. File
contents still require independent inspection; observations do not prove causal attribution.

`browser_resources.py` owns constrained file retrieval from an observed link or current non-HTML
HTTP(S) document. Document-only retrieval skips main-world input preflight while retaining native
source checks, credential audits, endpoint admission, account locks and task/control fences.
`browser_resource_stream.py` owns a native isolated-world, abortable same-origin GET/blob reader;
`browser_public_resource.py` owns credential-free opaque-origin document GETs through the existing
browser proxy. It sends no cookies/auth, inherits no environment proxy, refuses redirects, HTML,
compression and incomplete/oversized responses, and never changes CSP/JavaScript permissions.
Its scope says `credentials: omit`; authenticated sandboxed resources may refuse. Shared
`browser_resource_lifetime.py` polls ownership while either reader waits for headers/body.
No model-supplied URL/headers/scripts are accepted. Redirects refuse, bytes cap at 50 MB,
chunks at 64 KiB and transfer time at 20 seconds inside the existing operation budget. Original
node/tab/frame/loader, full privacy and task/control checks precede GET and every retained chunk.
Website-held headers/body reads poll ownership; Stop/Take over abort without further capture.
Reader/object and file finalization cleanup drains through cancellation. Existing `Transfers`
receipts expose progress/failure/unknown/completion; retained polling never repeats the GET.
The first nonzero byte progress is persisted immediately; later updates keep their existing
half-second throttle so a stalled server cannot hide the first received bytes.
Exclusive completed destinations and normal file inspection preserve content verification.

Task Chrome disables local File System Access pickers so compatible sites use the checked
download path; origin-private storage and scoped uploads remain available. See
`docs/adr/2026-10-25-browser-local-saves-use-task-downloads.md`. A site without a download fallback
requires a truthful unsupported result; a screenshot never substitutes for its native export.
