# Files

Files a tool reads or carries: a file the user sent, a file's words, connected drives, card files, the file shape and its sources, copies onto the cloud computer, saved results, the file tools, moving in and the Notepad. Moved from `atlas/tools/AGENTS.md`.

- `message_files.py`: `ReadMessageFile` (chat only): a file the user sent with a message in this
  session, by `file_id`. Documents, data, web pages, code, notebooks and email files go through
  `integrations.file_text`, over 30,000 characters saved whole (`kept`) and marked
  `FROM_OTHERS`; a picture is looked at (`look_at(..., rep_file=True)`, so with words for the
  user's own pictures, never the browser's) with the model's `question`. A recording (Audio) is
  heard by `context.services.transcriber` (`integrations.deepgram.Transcriber`: one channel, the file's
  kept media type, streamed from the kept file a chunk at a time; a video's sound the same way)
  the first time it is read, by the speech model the user chose then (`voice.speech_model`,
  `voice.chosen_speech.ChosenFiles`). A cloud model (`voice.cloud_stt.CloudFiles`) is sent the
  file in 30 s parts cut at pauses and answers text only, so its words are spread over each part
  as one voice. On this
  computer (`voice.local_meeting_stt.ParakeetFiles`, the default) PyAV decodes any audio or video
  kind chat takes to 16 kHz mono, cut into the meetings' 90 s windows with their 2 s overlap,
  heard with word times, its voices told apart by the meetings' speaker labels (downloaded on the
  first file; without them every word is Speaker 1). Its
  transcript, a line a turn ("Speaker 1 (0:01:23): …"), its length and its number of speakers are
  kept with the file (`store.message_files.keep_transcript`, table `message_file_transcripts`,
  deleted with the file and so with the session) and every later read reuses it, a long one
  `kept` like any other read; a file given as a card question's answer (`task_inputs`) is heard
  and kept the same way. A recording that couldn't be heard (`ListenFailed`: Deepgram refused,
  the local model is still downloading, the file has no sound or isn't one av reads) is the
  error, nothing kept, so the next read hears it again; with no transcriber (Deepgram chosen,
  no key) the read says Atlas can't listen to audio here. It is never a meeting or a Recording. The note a user message carries
  (`api.message_files.carried`) names each file's `message_file_id`, says it works anywhere a
  file is taken (the file shape) and that the user's file never changes, and, with a cloud
  computer, that `CopyToCloudComputer` puts it where code runs.

- `file_words.py`: a file's words for the three tools that read one with the common reader
  (`ReadMessageFile`, `Read` with a `machineId`, `ReadConnectedFile`, each taking `pages`: "7",
  "21-40", "21-"): a PDF's pages asked for in page order, its text pages as text and each
  scanned page (`Extraction.scanned`) rendered (`file_text.page_picture`) and read by a look
  asking for its text (`rep_file=True`, four at once), its words under "[Page 3, read from a
  picture of the page]". At most 20 scanned pages a read (`MOST_SCANNED`): the read stops before
  the 21st, and its message says how many remain from which page and how to read on (a sentence
  naming the tool, for the model). A page a look can't read says why in its place; with no
  poppler (`file_text.renders_pages`) or no look, scanned pages are marked unread and the message
  says Atlas can't read scanned pages here. Any other file, or a PDF with no scanned page and no
  `pages`, reads as `file_text.text_of` gives it.

- `files.py`: `SearchConnectedFiles` (Drive's search, every account, newest first; Google's
  Drive may show Atlas only the files it made (`drive.file`), and a search of an account that
  granted no more says so in its message, pointing to a Doc, Sheet or Slides file's link; Drive
  matches `name` only from the start of a word of the name, which its description tells the
  model, pointing it to `words` for a part inside one; OneDrive's is Microsoft Search with the
  kind in its KQL, `filetype:` or `IsContainer:true` for folders, sorted newest first by
  Microsoft only when there are no words, as Drive's is) and
  `ReadConnectedFile` (Docs exported as Markdown, Slides as PowerPoint through the common reader, Sheets through
  the Sheets API as CSV per sheet; a Google Doc, Sheet or Slides file Drive doesn't show Atlas, by
  its id or link, through Docs, Sheets or Slides themselves (`integrations.google_documents`,
  `Files.readable`), while a file is attached only when Drive shows it (`Files.item`); PDF text
  page by page (scanned pages read by looking, `pages`
  reading on, `file_words`: the connection hands back the bytes, `files.words_or_bytes` and
  `slack_files.readable_content`), Word/PowerPoint Markdown, modern/legacy
  Excel rows, notebooks' cells, email files' header, words and attachments' names, and data, web
  pages and code through the bounded `integrations.file_text` reader, an
  email attachment by its `message_id` and `attachment_id` from `ReadEmailThread`); text over
  30,000 characters comes back as its start and end, saved whole (`kept`). `ReadConnectedFile`
  also reads a file posted in Slack, by its id (`F…`) or link as a Slack result gave it
  (`integrations.slack_files.slack_file`: Drive's ids hold lowercase letters and OneDrive's a slash,
  so the shape tells them apart), in the workspace `workspace` or the link names, else the first
  workspace whose `files.info` has it (`connections.slack_files.posted`, its `NotPosted` the
  tool's refusal, as through file sources, which `SendEmail` and `SendSlackMessage` name files
  through); it
  is downloaded with the user's token from `https://files.slack.com/` only (any other address Slack
  names is refused unasked) and read as other files are. A file Slack only links to (`is_external`)
  or that can't be read as text is refused before anything is downloaded. `contacts.py`:
  `FindContacts` over contacts, people emailed and the directory: at Google, only on an account
  that granted Contacts before Connect Google held it back (`integrations.google.HELD_BACK`). Google's search of contacts and
  people emailed is warmed up (an empty query, as Google asks) before a search when the
  account's last warm-up in the process is five minutes old or more (`connections.google._WARM_FOR`), and a source Google refuses is named under `"problems"`
  (`PeopleFound.problems`), never shown as no one found. An account Google says has no directory
  (a personal one: its directory search answers 400) isn't asked for it again in the process.
  `SaveEmailDraft` keeps one draft of Atlas's own per thread: a reply drafted again on a thread
  where Atlas saved one (`store.saved_drafts.on_thread`, by connection, thread and the draft's id
  in the mail) updates it (`mail.save_draft(replacing=)`: Gmail's drafts.update; Outlook makes the
  new draft and moves the old one to Deleted Items, as Graph can't swap a draft's attachments)
  only while it is still as Atlas left it (its version, Gmail's message id or Outlook's
  changeKey, unchanged). A draft the user changed since stays as they left it: nothing is saved
  and the model hears so (`DraftChanged`). Once the user sent or deleted it a new one is saved;
  What Atlas did keeps one row for it. A draft saved in the user's mailbox stays there when the
  card of the work that saved it ends: only the draft card on Needs you ends with it.
  `SendEmail` and `SaveEmailDraft` refuse, before any card or draft, an email to anyone Left
  out on their Rolodex page (`store.left_out.left_out_among`), saying who left them out and why
  (`store.left_out.refusal`): the user (telling Atlas to write to them again lifts it), or they
  asked not to be written to. The model reads the page's reason as the page keeps it, about "the
  user", and so does a failed card's problem, which its card and What Atlas did say to the user;
  where the refusal reaches the user as written (Approve's alert, a calendar offer's error,
  Compose) it is said to them (`approval_authority.refusal_to_user`, "you said not to text her"). `EditCalendarEvent`
  refuses an invite to them in the same words, and
  Approve refuses (and sending fails) a card to someone left out since it was made. Texts, Slack
  DMs, and Twilio SMS and WhatsApp sends check Left out the same way, a number however it is
  written (`slack.md`; `tools.messaging_actions.check_recipient`
  before a Twilio or WhatsApp send's card and again before it goes).
  Both put the user's own signature for the account (`mail.signature`: Gmail's send-as signature;
  Outlook keeps its own where Graph can't read it, so none) under the body, on the card and as it
  goes, and the body's only marks are those `integrations/email_format.py` draws (a heading or
  italics the model slips in go as bold and italic, never as symbols). An email a campaign Atlas
  runs sends (the campaign operation this call is, `store.stackless_campaigns.funded_send`) also
  carries the footer from the user's business address (`atlas.business_address.footer`) as the
  card's `footer`, after the signature; no argument writes or removes it, and without the address
  it refuses (`NO_ADDRESS`). A reply's card carries the
  email it answers (`approvals.email_original.answered`) with a preview of what it newly says
  (`integrations/mail_quoted.preview`: not the mail it quotes, its signature or its addresses) and
  how many messages the thread has; `approval.thread` and `approval.original` read the thread
  and any message whole, the earlier mail it quotes folded, the pictures it carries inside itself
  (`MailMessage.inside`, never among its files) in place, its links opening in the browser.
  The sample mail in `tests/fixtures/emails` (`tests.fakes.email_corpus`) is how real senders
  build it; reading changes are tested against all of it through both providers.
  Their `attachments` take any file in the file shape (below), pinned through file sources before
  any card or draft (`file_shape.asking`: the run's connections, session and task), a file in
  one of several accounts looked for in the email's own (`Asking.near`); over 24 MB in all
  (`approvals.MAX_ATTACHED`, as far as sizes are known, `file_sources.total_over`: a Doc's PDF is
  weighed only after Send) is refused before any card, with words offering to put
  the files in Drive with `UploadFile` and send the link. The card's `attached` names
  each with its size and source (`CardFile`: `file`, `email`, `cloud_computer`,
  `message_file`, `published`, `slack`), each opening beside the chat through
  `approval.card_file`, which reads it through file sources (`fetch`, digest-checked) as Send
  would (a Word, PowerPoint, notebook or email file's words, a workbook's sheets and a HEIC or
  TIFF as the picture the engine draws through `approval.card_file_text`, `_sheets` and
  `_picture`, `api/file_reads.py`); Send fetches each the same
  way (`file_sources.fetch_all`), and a changed or deleted file sends nothing and the card says
  which.

- Card files (`atlas.approvals.card_files`): an email card's `attachments` and a Slack or text
  card's `files` (the kind's `KindFacts.files_field`) are the payload entries file sources pinned,
  in order. `KindFacts.editable` holds `files` for `email.send`, `slack.send` and `imessage.send`: the
  user's edit (✕ on the card; never merged into the payload, whose Slack and text `files` it
  would otherwise overwrite) is the positions of the stored entries that stay, strictly increasing, and `card_files.kept`
  keeps exactly those, refusing anything else (a new entry, a reorder, one twice, a position the
  card hasn't), so what goes is what the card showed. Keeping them all leaves the card unedited;
  with none left the send is its words (an email without attachments, a Slack message posted
  with `chat.postMessage`, a text without files); a text left with neither words nor a file is
  refused ("Keep a file or write some words"). Removing files only shrinks what was checked at
  proposal (24 MB an email; 100 MB and 10 files a Slack message or a text). The model's outcome line names the files that
  went by the card's payload key (`attachments now Contract.pdf` on an email, `files now …` on a
  Slack message or a text). Another kind takes the edit by giving its record (`atlas.card_kinds`)
  its payload key as `files_field` and `files` in `editable`.

- The file shape and file sources (`atlas.connections.file_sources`): every tool that takes a
  file names it one way, its schema's items `file_sources.SHAPE`: exactly one of
  `message_file_id` (a file the user sent in this session, in a Subagent's chat (its root's
  session: a deck's builder starts from the template the user sent), or one given with the
  answer to the run's task's card's question, as `ReadMessageFile` reads it through
  `task_inputs.readable_for_task`; another chat's, another card's or a routine's is refused),
  `published_id` (a file Atlas made), `path` (the task's cloud computer downloads or work folder),
  `file_id` with an optional `account` (a Drive or OneDrive file, or a Slack file's `F…` id or
  link, told apart by shape as `ReadConnectedFile` does, found by
  `connections.slack_files.posted`), or `message_id` + `attachment_id` with an optional `account`
  (an email's attachment). Any of them naming a saved email file (`.eml`, `.msg`) may add
  `inside`, the name of a file attached in it: the entry keeps the email's own (`of`, fetched and
  checked again whenever the file is) and the attached file is taken out each time
  (`file_text.attachment`); `ReadMessageFile` takes `inside` too. A Drive, mail or Slack file is pinned through the `account` named,
  else the only connection that allows it, else the one the work is for. `pin` (before a card or
  draft) resolves it into a payload entry with its name, size and media type: `source`
  `message_file` (the `session_id` it is kept in and its digest), `published` (its digest),
  `cloud_computer` (its digest, task and epoch), or `file`, `email` and `slack` (their
  `connection_id` and `account`), refusing in the model's words (`file_sources.Refused`, with
  `ONE_FILE` for a shape naming none or several). Before a card, `total_over` says what pinned
  files come to when it is more than the card carries, as far as their sources said their sizes,
  for the tool to refuse them in its own words (24 MB an email, 100 MB a Slack message or a
  text). `fetch` reads an entry's bytes after Approve,
  checked against the pinned digest; a changed or gone file (a message file whose chat was
  deleted, a published file no longer kept) is a `ProviderError` saying which. An entry a card
  made before file sources (no `connection_id`) is fetched through the card's own connection.
  After Send, `fetch_all` fetches every file a card sends in its order, stopping once they come
  to more than its most, a failure a `ProviderError` ending in the card's own "Nothing was
  sent." / "Nothing was shared." (the email card's Send, `slack_shares.share`,
  `text_files.staged`).
  `bytes_now` pins and fetches at once, for private work, with an optional most size checked
  before fetching when the source says the size (`within`). A file known only by its name goes as
  `guessed` types it: Atlas's own type for words it reads (a `.ts` is TypeScript, never the
  common table's video), else the common guess. Every send's `attachments` (email, Slack, text), the
  document tools' `source`, `CopyFromCloudComputer`'s, `CopyToCloudComputer`'s and `UploadFile`'s
  `from`, and `DownloadFile` take it. Their descriptions say so in
  one set of words: `ONE_FILE` (each way to name a file), `NAMING` (it, for a parameter taking
  files) and `REACHABLE` (which files, for a tool's own description); the registry's descriptions
  of requested actions leave the list to the parameter, since the harness never imports file
  sources. `MB` is the megabyte every size limit is counted in.
  `file_shape.py` is the tools' side: `named` (an argument as the file shape; a path given as
  text, as calls and cards made before it named a cloud computer file), `said` (how a tool
  card's line says the file: a cloud computer path as it is, any other way in words such as "A
  file you sent", never the shape's JSON; `Line(..., shown=said)`), `asking(context,
  near=None)` (the run's `Asking`, for pins), `pinned` (each file an argument names, pinned for a
  card, as email, Slack and iMessage propose) and `file_bytes` (a file's name, type and bytes for
  private work: through `bytes_now`, an `expected_digest` beside the shape checked; a cloud
  computer path alone (`way_of`) is read through `ask_cloud_computer`, so the task folder,
  the dispatch guard and Stop apply as to other cloud computer reads). What changes a file always
  makes a new one: the user's message file is never written.

- `cloud_computer_copies.py`: `copy_reachable_file`, for `DownloadFile` (a drive, email or
  Slack file) and `CopyToCloudComputer`'s `from` (a file the user sent, one Atlas made, one
  already on the cloud computer; both chat only, only with a cloud computer,
  `check_fn=cloud_computer_configured`): any file in the file shape (`file_sources.SHAPE`) onto
  the cloud computer, up to 100 MB (`MOST_UPLOADED`, refused
  before downloading when the source says the size), through `upload_to_cloud_computer`: the
  service's `/files/upload`, about 4 MB of base64 a chunk, into the home folder's `~/uploads/`
  (" (1)", " (2)", … when the name is taken), or the task's `work/` while the cloud computer
  still runs the older release, as its move-in refusal establishes. It tries up to 20 names, a slash
  in a Drive name made a dash; the server's message file stays the master; it returns the `path`, which Shell, the file
  tools, `AttachFileToElement` and every tool taking a file then take. It is private preparation
  inside Atlas (no card, not reviewed on one) and reaches no device, so unlike a copy from the
  user's computer it is not scope-checked (`tool_effects.private_work`); it acts
  (`Effects.acts`), as `WriteFile` does. Editing, attaching and saving need no copy: those tools take the file.

- `saved.py`: how a tool saves a result too long to send (`atlas.store.saved_results`): the
  whole text, kept in its session's own folder on the server for as long as the session (deleted
  with it), shown to the model as `saved/<name>.txt`. A tool hands a
  text too long to send to `kept(context, title, text, chars)`, which answers its start (three
  quarters of `chars`) and end with the left-out lines named between them, plus `saved_as` (the
  path) and a `note` saying how to read on with `Read` and `SearchFiles`; an API's JSON
  answer goes to `answered`, which lays a long one out a field a line before keeping it; a
  result whose parts were each cut to fit (email, Slack) saves its whole with `saved_whole`. A
  saved result is
  named by its title and text, so new text never changes an earlier result under its name, and
  the same text saved again is the same file. Lines are wrapped at 2,000 characters when saved,
  so every character can be read. A session begun before saved results could be read (its pinned
  tools, `ToolContext.offered`, lack `Read`) gets only the start, with a note saying so, and
  nothing is saved for it.

- `file_tools.py`: Hermes's four file tools over one set of folders
  (`docs/adr/2026-10-10-atlas-files-are-saved-results-and-the-cloud-computers-folders.md`): `saved/`
  (this session's saved results, on the server, read only), `notepad/` (the session's Notepad, on
  the server, `notepad_files.py`) and the cloud computer's home folder (its service's `/files/*`,
  through `atlas.integrations.cloud_computer_files`, which answers each as a typed result; a full
  path under `/data/` names the same file): `~/…`, or any other relative path in the task
  folder. `cloud_computer_asks.run_asker` sends the session's task folder
  (`store/task_folders.py`: `chats/<name>` from the chat's title the first time it uses the cloud
  computer; a run's routine's `routines/<name>`, named when the routine is saved and shared by
  every run, or the folder its one old Project moved to; a job's or event's `~`, the home
  folder's top; all kept through renames, a taken name numbered ` (1)` and on) as the `Asker`'s
  `folder` with every request
  (`docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md`). The home folder reaches the
  model only as `~/…` (`atlas/home_paths.py`): `/data/home` in a `/terminal/` or `/files/` answer
  (`cloud_computer_answers.action_answer`) and in a path the model gives (`folders.plain`) becomes
  `~`, and a published file records its path from `~/` (`published_files.normal_path` with the
  task's folder), as MEDIA lines name it; a `~/` path into `chats/`, `routines/`, `uploads/`,
  `downloads/` or `earlier/` (or an old Project's moved folder) is the cloud computer's, any other
  the Mac's. Tool descriptions name only `~/…` and the task folder; an old task's `work/…` still
  opens its moved files. A cloud computer still on the release before the home folder refuses
  the `folder` field unread, and the request is sent again without it
  (`cloud_computer_http.send_request`). Any other path, `..`
  included, is refused before anything is asked. `Read` (once `read_file` and
  `mac_file_read`; always sent) answers `N|text` lines from `offset`, back from the end when
  negative (2,000 lines and 32,000 characters at most, `total_lines`, `next_offset`,
  `line_pages.py`), what a look at a picture on the cloud computer sees, or with a `machineId`
  a file on the user's Mac (`mac_files.read_on_mac`; a file whose ending names no kind is read
  when it is plain text, as the cloud computer reads any, `file_text.plain_text`, so a Mac
  coding job's `transcript.jsonl` reads); in a money check both open only `saved/`
  (`file_tools._within_reach`);
  `SearchFiles` takes a regular expression (case ignored, may match across lines, stopped after 2
  seconds, off the event loop) under `path` (default `saved/`), each match with `context` lines
  (`N:` matched, `N-` around), 50 a call with `next_offset`, or `output_mode` `files_only` /
  `count`, or `target` `files` to find files by a name's glob (a search counts 1,000 places at most
  and says so; a saved result named that isn't there names those that are); `WriteFile` writes a
  cloud computer file whole and `EditFile` replaces text in one (exact, else line for line with the
  spaces at each line's ends ignored; once unless `replace_all`; answers a diff). The cloud computer
  writes over a file only once the session has read all of it as it is now, none of its lines cut
  short, or wrote it (Hermes's rule, kept by the service, which sees every request's session); a
  EditFile made without reading the whole file doesn't count. `WriteFile` and `EditFile` are offered
  always and sent up front; without a cloud computer they write only `notepad/`, and `saved/`
  refuses them. `DeleteFile` moves a cloud computer file or folder to the trash
  (`/files/delete`, kept 30 days before it is emptied; nothing restores from it, so the tool
  never promises the user it can be got back), never a Notepad page or saved result; it acts
  (`Effects.acts`) and declares `AsItRuns` (Auto Review checks each delete as it runs, as it does
  `Shell`), and the tool descriptions steer Atlas to it rather than `rm`. The tools wait on the cloud computer as the
  browser tools do (`cloud_computer_asks.py`: `ask_cloud_computer`, ended by Stop). Pattern source:
  Hermes's file and web tools (truncate and store, then
  `Read` and `SearchFiles`).

- Moving in (`moving_in.py`): before its first ask of a cloud computer, `ask_cloud_computer` sends
  the move list (`atlas.store.home_moves`: every task with its folder's name in `~/earlier/`, from
  its family root's chat title or routine name, and every Project kept from before they were
  dropped, which moves to `~/<project name>/`) unless `home_move_ins` records
  that computer's address as acknowledged. The skills in the answer are installed as the user's
  own (`skills.management.install`; one whose name is taken is skipped), the old
  `project_skills/` cache is deleted, a routine with exactly one Project takes the folder the
  answer says that Project moved to as its task folder (`task_folders.take_over`), and the
  address recorded with the tasks the answer says had old folders moved (`tasks`) and the
  folders it says the Projects moved to (`home_moves.moved_folders`, which `home_paths.in_home_folder` matches a `~/` path's first part
  against exactly). One move at a time per address: an ask while it runs waits for it
  (`asyncio.shield`, so a stopped run leaves it going). A failed list is sent again on the next
  ask; one an older cloud computer refuses (404, no move-in route: `OlderRelease`) is not sent
  again until the machine broker next starts it (`MachineWake.starts`, counted once per start as a
  wake first finds it starting, by the asks' own wakes, so no ask makes a broker call of its own): the ask that starts it, its
  wake done before the list is due, sends it.

- `notepad_files.py`: the file tools on the session's Notepad
  (`docs/adr/2026-10-14-the-notepad-lives-on-the-server.md`): flat pages `notepad/<name>.md`
  (lowercase letters, digits and dashes), rows in `atlas.store.notepad` deleted with the session,
  each write redacting recognizable credentials and moving the page's revision, and refused,
  changing nothing, when the session's pages would hold more than `execution.notepad_bytes`
  (1 MB). A call reaches its root task's session's Notepad, so a subagent shares the Notepad of
  the chat that assigned it. `WriteFile` replaces a page only once this task read all of it as
  it is now, or wrote it (Hermes's stale-write rule, recorded per task in `notepad_reads`, the
  revision checked again in the write's transaction), else it answers Hermes's refusal and
  changes nothing; `EditFile` needs no read, and an edit of a page the task never read whole leaves
  it unread. `Read` reads a page's lines, wrapped as saved results' are
  (`saved_results.wrapped`); `SearchFiles` searches all pages, or just the one a path names, by
  pattern (`saved_results.search_texts`) or name; `WriteFile` makes or replaces one; and `EditFile`
  replaces text by the cloud computer's own rule (exact, else line for line with end spaces
  ignored) and answers a diff. Without a cloud computer, a write anywhere else is refused naming
  `notepad/`. Reads and searches are labelled `FROM_THE_NOTEPAD`, which may quote others. A page
  is never published (`PublishFile` refuses `notepad/`, so a `MEDIA:` line naming one makes
  no card), a Notepad write never counts as acting (`acts.py`: `acts` takes the call's arguments,
  so a Compose answer after one is still words for Tab), its steps read "Noted what it found",
  "Read what it noted", and `shown_summary` drops any sentence naming the Notepad, so the user
  never sees a page's path. `folders.py` reads a path the one way all of these do.

Supported documents on the cloud computer (PDF, Office, notebooks, email files:
`file_text.is_document`) also use `integrations.file_text` through
`cloud_computer_files.file_lines`, after a task-scoped byte request with its task folder and
dispatch guards. `Read` paginates the extracted words with the existing line interface;
text files, a web page's markup among them, stay the service's lines, as Atlas edits them.
`saved/` still holds only session results. Text-file searches and writes retain their existing
service behavior.

`ReadMessageFile` also reads answered inputs retained by its owning execution card, including
that card's discussion and child family; it refuses unrelated cards and chats. Uploaded contents
are source evidence and never extend action permission.
