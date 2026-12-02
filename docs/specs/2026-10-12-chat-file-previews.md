# File previews and the cloud computer beside the chat

Atlas's words are markdown while they stream: `components/markdown-repair.ts` closes the bold,
italics, strikethrough, inline code and fences a streaming answer has opened and shows a link's
words until its address arrives.

A file Atlas makes in chat reaches the user the Hermes way. Chat sessions that can publish are told
(`CHAT_FILE_CARDS`) to publish a finished file with `artifact_publish` and then write `MEDIA:<path
on the cloud computer>` on a line of its own. Each published file records its `source_path`; when a
run completes, the harness publishes every named path its task hadn't. An Office file on the
cloud computer is published with a PDF copy LibreOffice makes in the task's folder, hidden from lists; `artifact.preview`
serves it when the file has no rendered preview of its own, and when it has neither, the engine
renders the pages the first time a preview asks and keeps them as its rendered preview. The desktop turns each whole `MEDIA:`
line outside a code fence (backticks or tildes, closed as CommonMark closes them) into a file card
where it stands, matched by `source_path` to the session's published files, both in one spelling (no
`./`, a task folder's full path from that folder on; another task's folder is never this task's
file): kind, name and size, Open preview / Hide and Download; a picture shows small instead. A path
with no published file says the file isn't available. Files a reply made that no line names get
cards at its end: a stored reply's by its id, a live reply's by the files it claimed as it finished.
Copy, Tab, routine results and page answers drop `MEDIA:` lines.

The side pane sits beside the messages and shows one item at a time: a file's preview (a PDF's
pages, an Office file's PDF copy, a picture, a video, a text file's words, or a web page running
sealed on its own `atlas-page:` address with no network and no access to Atlas) or the Screen. Its
switcher lists what the user opened in the session; a file has Download and Save to Drive; Expand
gives it the page; Close puts it away. The user drags the line between chat and pane to size it (one
width, kept on this computer). Previews read well: a PDF fills the pane with a page counter and
zoom, a workbook or CSV is a sheet grid (lettered columns, numbered rows, a tab per sheet; a
workbook the engine can't read shows its PDF), code is numbered lines in colour, markdown is a
document page, a picture fits until pressed. An Office file whose pages can't be drawn shows its
words as a document page (a deck's under a heading per slide, with its speaker notes) under one
line saying so, with Retry preview. Words the engine cut short say so (a CSV's grid leaves out the
cut row). An open preview keeps its place when the window comes back into view; it reads its file
once while it is open. A file the user sent and a card file (an email's
attachment, a Slack message's or a text's file) open there too: from their bytes, or a Word,
PowerPoint, notebook or email file as the words the engine reads of it, a workbook as its sheet
grid (its words when the engine can't read its sheets: Atlas makes a PDF copy only of a file it
made), and a HEIC, HEIF or TIFF as the JPEG the engine draws of it, downloaded as it was sent. Each step under the Screen says when it happened. A finished answer's newest file, and the Screen when Atlas starts browsing, open only into
an empty pane the user hasn't closed in that session. At 900px and below the pane takes the chat's
place with Back to chat. A reopened session starts with it closed.

Since 2026-11-11 a reply carries no compact cloud computer card (Grok Bot's way): a chat that used
the cloud computer has one Cloud computer entry at its top, with the computer's stage (Sleeping,
Waking up…, Awake), lit while Atlas or a helper is on it, whose click shows the current computer
(`docs/guides/desktop/screen.md`). The only computer card in a reply is Atlas asking the user for a
step there. In the pane the Screen keeps the display's 16:10 shape, with Take over or Hand back
and the page's title and address.

Decisions: `docs/adr/2026-10-12-file-previews-open-in-a-side-pane-beside-the-chat.md` and
`docs/adr/2026-10-12-web-page-previews-run-sealed.md`. Stories and tickets:
[the agreed spec](../../.scratch/chat-preview/spec.md). Engine socket tests cover source paths, PDF
copies, run-end publishing, workbook sheets and step times; whole-main-window tests cover streaming
markdown, cards, the pane, pictures, sealed pages, code colours, the sheet grid, auto-open, the
Cloud computer entry, old sessions and Back to chat. Not
verified here: the sealed frame's isolation in a packaged build (proven structurally), and the
LibreOffice conversion on a real cloud computer (proven against the fake).
