# Files Atlas reads

Saved results, the Notepad, reading binary files (`integrations.file_text`), pictures prepared for the model, the table of file kinds, and saved workbook checks. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

- Saved results (`atlas.store.saved_results`, `paths.saved_dir()`): the whole text of a tool
  result, request or Subagent report too long to send (`task_sources.bounded`/`report` save the
  run's long text there too), a folder per session named by a digest of its id (0700), each result
  a `.txt` wrapped at 2,000 characters a line, kept as long as the session:
  `sessions.delete_session` deletes the session's. Retained sources from before (`task_sources`
  rows) stay readable by `Read` at `saved/<source id>.txt` and by `ReadRetainedSource` in sessions
  pinned with it. Only `atlas.tools.file_tools` reads them, by a
  name the store made. `wrapped` is how a long line is cut, which the Notepad's reads share.

- The Notepad (`atlas.store.notepad`, `docs/adr/2026-10-14-the-notepad-lives-on-the-server.md`):
  pages as rows in `notepad_pages` (deleted with the session), never a folder on disk. `write`
  redacts credentials, checks the page is still at the revision the writer saw (`Changed`) and the
  session's pages stay within the limit (`TooLarge`) in one transaction, then moves the revision;
  `notepad_reads` records the revision each task last read whole or wrote (deleted with the task).
  Only `atlas.tools.notepad_files` writes it; `harness.task_context` lists its pages' sizes.

- Supported binary-file reading belongs to `integrations.file_text`, shared by every Atlas feature
  that needs file contents (connections, chat, Compose and cloud-computer read_file). `extract`
  accepts
  already-authorized bytes and returns complete/incomplete/failed text, PDF pages and spreadsheet
  rows. Call it through `asyncio.to_thread` from async code. Word and PowerPoint use MarkItDown's
  explicit stream converters, without plugin registration, remote conversion or model calls;
  modern Excel uses openpyxl and legacy Excel uses xlrd for cached rows, never evaluating formulas.
  Missing modern formula caches and PDF pages without text are explicitly incomplete (the
  problem names those pages as scanned, which `ReadMessageFile`, `Read` with a `machineId` or
  `ReadConnectedFile` reads by looking, for readers that can't look). Interactive
  reading may use marked fallback text.
  A PDF's scanned pages (`Extraction.scanned`: no text of their own, or fewer than 16 characters
  beside a picture, a scanner's or fax's stamp) are named for the tools that read a file to look
  at (`tools.file_words`); `page_picture` renders one as a JPEG 2048 pixels on its long side
  (about 186 dpi on a Letter page) with poppler's `pdftoppm`, in a disposable process of its own
  (`page_render`) with the parser's memory, time and output limits. `renders_pages` says whether
  poppler is here: the server's provisioning and CI's python-tests job install `poppler-utils`;
  a Mac without it reads scanned pages as unread, said so.
  Notebooks (`notebook_text`: cells in order, code fenced in the notebook's language, text outputs
  cut to 2,000 characters, picture outputs named) and email files (`email_file_text`: `.eml`
  through the standard library's `email`, `.msg` through python-oxmsg; header, words with HTML
  turned to text, attachments named and sized) parse in the same disposable worker, which also
  takes one attached file out whole by its name (`file_text.attachment`, `extract(inside=)`) for
  the reader to read by its own kind.
  `readable` knows a file by its ending when the media type is generic or wrong (`.yaml`, `.ts`
  guessed as video, `.ipynb`, `.eml`, `.msg`, code); `is_document` tells the kinds it converts
  from text files read as written, which the cloud computer keeps as its service's lines.
  Parser limits come from `file_reading` in config.yaml (`FileReadingSettings`, kept in
  `atlas/file_limits.py` so the parser process, started for each file, loads none of config's
  models); Linux workers cap allocated data memory as well as input, package expansion, output
  and wall time. RLIMIT_DATA still counts what libraries reserve per core (OpenBLAS's thread
  buffers, LibreOffice's threads' malloc arenas), so every program the engine starts holds those
  pools to one (`paths.program_environment`) and a cap holds the same work on 2 cores as on 64.

- Every picture going to the model is prepared by `atlas.pictures` (`for_model`, or `prepared`
  off the event loop; a leaf importing nothing of Atlas, `[tool.importlinter]`, which owns the
  `Picture` a message and a look carry; `docs/guides/harness/pictures.md`, Pictures go as the model
  takes them): at most 2048 pixels on its long side, upright, JPEG or, with transparency, PNG,
  its media type read from its bytes. HEIC and HEIF open through pillow-heif (its wheels bundle
  LGPL and GPL libraries, `THIRD_PARTY_NOTICES.md`), kept to that one module. The user's message
  file stays as sent. A scanned page is rendered at the same size and JPEG quality
  (`page_render` reads `pictures.LONG_SIDE` and `JPEG_QUALITY`). Why, and the licence trade-off:
  `docs/adr/2026-10-15-pictures-are-prepared-for-the-model-on-the-server.md`.

- The endings of the kinds of file Atlas reads beyond pictures, audio and Office (data, web
  pages, code, notebooks, email files) are one table, `atlas.file_kinds` (a leaf importing
  nothing of Atlas, `[tool.importlinter]`), which the message files' `KINDS`, the common reader's
  endings and a published file's preview all read. The renderer's composer takes files by the
  store's `KINDS`, generated into `desktop/src/contract/generated.ts` as `MESSAGE_FILES`
  (`docs/adr/2026-10-15-the-kinds-of-file-atlas-reads-are-one-leaf-table.md`).

Saved XLSX inspection and cloud publication compare the retained formula values against an
independently recalculated disposable copy whose old caches were cleared. Original bytes and
digests remain unchanged; failed or unavailable checks are retained and exposed, while native
conversion returns a new calculated copy. External/executable formulas are refused before
recalculation, including inspection and conversion, with cell and scoped named formulas checked
before a source reaches the converter. Legacy or unsupported spreadsheet sources require an
authorized custom workflow; volatile results and their dependents have unavailable retained
comparisons rather than false cache failures. See
`docs/adr/2026-10-21-saved-workbook-checks-preserve-the-file.md`.
