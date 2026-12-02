# Documents

What `document.list`, `document.get` and `document.read` serve, and how each kind of document is read. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

`document.list`, `document.get` and `document.read` (`api/brief_handlers.py`) serve everything
Atlas wrote for the user (`.scratch/documents/spec.md`), assembled in `api/written_documents.py`:
brief editions, the PDF, Office, Markdown, text and web-page files Atlas made in the user's chats
(`store/published_files.made_in_chats`, chats as `sessions.REPS_CHAT` defines them, never Compose,
a page's ask or a brief's session), and the same kinds of file their routines' runs made
(`made_by_routines`, never a brief's run), and those work Atlas started on its own made (kind
`atlas`, `made_by_atlas`: a card naming no routine, outside the user's chats, named for the card's
heading), each the newest of its name in its chat, routine or piece of work. Only a file that
reached the user is a document (`published_files.delivered`): one a chat sent them (SendToUser
attached it, `sent_files`), one a background run's result linked (its card's prepared files), or a
Doc or Canvas the chat's own work made, whose card shows in the chat as it is made; a draft made on
the way stays its work's own, as Grok Bot keeps scratch work in the task's workspace and delivers
only the result (~/code/atlas-studies/grokbot/official-docs/files-and-results.md:133-134). A deck's
storyboard is never a document, sent or not (`document_sources.storyboards`): it is the work asking
whether its plan works, a step on the way to the deck, so Documents lists only the deck, and
nothing when the user never approves the plan. A file a Subagent
made, or one made while the user discussed a card (`execution.ask`), belongs to its root work
(`published_files._WORK`: up `tasks.parent_id` to the root task, and from a card's discussion
session to the card's task) and is listed under that work's kind, window and name; a page ask's or
Compose's root keeps theirs out. A Canvas (`.canvas.tsx`) is a document too, titled by
`canvases.title` and listed once, at its newest version, wherever each version was made. Each file
document carries `session_id`, its root work's session (a chat document's chat, which Open the
chat opens).
Each is listed for its window (a brief, routine report or own-work document seven days, a chat
document thirty, a meeting's brief or write-up until the day after it) and never deleted. A chat
document is read from when the chat sent it (when it was made, for a Doc or Canvas); a routine
report or own-work document is unread until
opened (`store/document_reads.py`). A
brief carries its sources (`store/brief_sources.py`): what its run's finished steps opened, read
off their answers by tool (`store/read_names.steps_read`; a Rolodex page by its name, a source
note not at all), never search hits, ids, paths or the model's words. A brief reads the Rolodex
with its page tools (`brief_execution.SOURCE_TOOLS`: a skill's `crm` and `wiki` both name them),
and a body that cites a page or source note by its path is kept with the page's name instead
(`store/briefs.py`).
Every document reads as one card (.scratch/home-today-output/issues/04): its `title` is a real
heading and its `preview` the line under it. A brief's title drops the kind its card's top line
says (`Post-meeting brief: Globex renewal call` lists as `Globex renewal call`; the stored title is
kept, and one that is only its kind stays for the card to head by its day). A morning brief is
titled by its headline, one line on what the day is about that its run gives in `SetBriefCategory`
(`headline`, asked in `brief_execution.MORNING_HEADLINE`, kept by `briefs.title_by_headline`; refused for a
meeting's brief, which keeps its meeting's name); one written before, or without it, is titled
only by its kind. A
file's title is the one Atlas gave it (a Doc's, or `WriteDocument`'s `title` kept in
`document_sources`), else the title inside it (`api/document_words.py`: a Markdown file's first
heading, a web page's `<title>`, an Office file's own title, read once per version from its first
bytes), else its name without the ending; `file_name` keeps the name. A file's preview is the line
Atlas wrote when it saved it (`store/document_summaries.py`), else its first sentence (headings,
greetings and labels skipped), else empty. Every preview is cut in one place,
`document_words.card_line`: whole when it fits 180 characters, else at the last sentence's end that
fits, else at the last whole word with "…", never mid-word. `made_in` stays its own, for the card's
top line.
