# Atlas skills and file creation

Superseded where it names Projects by [One home folder on the cloud computer](../adr/2026-10-31-one-home-folder-on-the-cloud-computer.md): Projects are dropped, and every task shares one home folder.

Atlas offers skill discovery/loading and native file tools in chat, Compose, proactive work
and child tasks. The approved scope and implementation tickets are in
`.scratch/skills-and-file-creation/spec.md`.

The registry supplies bounded skill metadata while skill_view loads full instructions or named
references, or searches every skill by a query. Personal drop-ins refresh between turns without changing frozen conversation
instructions. The metadata is built for every model request, so a package is read and hashed
again only once an entry in it changes (inode, size or change time, links not followed). Old conversations receive the skill tools once through a prompt-policy upgrade.
Selected Project/check-out packages are read through authorized cloud readers; detach fences
old work. The Skills page uses generated typed RPC contracts and the native package picker.

Skill metadata and complete instruction/helper packages receive bounded threat admission before
model use. Blocked packages remain inspectable through authenticated skill reads for repair, but
cannot supply prompt metadata or execute. Admission is cached by origin, exact content and scan
policy; load and helper execution consume a checked no-follow snapshot and refuse a version that
changed. Known binary assets/templates remain data, not admitted instructions. Static inspection
does not prove arbitrary helper code safe; its existing cloud sandbox still applies. The scanner
shares Memory's threat patterns and refuses incomplete instruction coverage rather than silently
checking only a prefix. The detailed implementation scope is in
`.scratch/prompt-injection-defenses/spec.md`.

Native PDF, DOCX, XLSX, PPTX, CSV and declared text creation runs in one disposable worker at a
time per Profile, outside the API loop. Inputs, Office package expansion, memory, bytes, pages
and elapsed time are bounded. Stop kills the process group and stale task ownership prevents
publication. No arbitrary skill code runs in the engine. Custom Python/JS/shell helpers use
skill_run and the existing cloud task sandbox; execution alone never verifies a deliverable.

Supported edits preserve originals and create an immutable Published file. DOCX/PPTX replace
text runs and append content; XLSX updates cells/appends rows/charts; PDF appends pages; text
replaces/appends content. A PPTX slide goes on a named layout of its deck (each result lists
the deck's layouts and their placeholders by role and side), fills the layout's placeholders in
order (a heading one short line, a picture's none), takes a table or a native chart where a body
placeholder is left empty, drops the placeholders it leaves empty, and carries speaker notes; a
new deck from a deck (mode create) keeps that deck's layouts, masters and theme but not its
slides. Inspecting a file (mode inspect) reads it and publishes nothing. The `slides` and `slides-executor` skills (Grok Bot's) are the deck workflow on top. Explicit UTF-8 cloud/Project text overwrites use the existing
serialized source writer with an expected digest; changed or missing versions are refused.
Other unsupported edits/overwrites require an authorized writer or appropriate helper. Any file in the file shape (a
file the user sent in the chat, a Published file, an authorized cloud/shared/Project file, a Drive,
OneDrive or Slack file, an email attachment) or a skill template can supply source bytes; a file
the user sent is never overwritten, its edits always new Published files.
DOC/XLS/PPT output and supported non-spreadsheet legacy input use genuine LibreOffice conversion,
preserving originals. Spreadsheet source conversion and inspection require validated XLSX;
legacy or opaque spreadsheet formulas need a separate authorized workflow.

Independent readers compare requested content/structure; conversion and inspection report
content as unavailable when no expected source comparison has been performed. LibreOffice creates cached workbook formula
results and known expected cells are compared. New header workbooks wrap and size research text,
freeze the header, filter only the contiguous table before the first blank row, and hyperlink
valid whole HTTP(S) source URLs; malformed URL text stays as written. Inputs use JSON numbers
for numeric cells; quoted numeric text is
never silently coerced. Prefer the native creator before arbitrary helpers when it covers the
requested output. Office/PDF rendering uses Poppler, then the
existing vision path inspects each page. Outcomes distinguish passed, failed, unavailable and
not applicable. Unsupported/malformed files are refused. Missing rendering/recalculation is
reported honestly. Published files retain checks and Office PDF previews after session deletion,
using the existing file download/Trail and capacity rules; preview deletion follows file deletion.

Server install/update provisions Writer/Calc/Impress, Poppler and fonts; the locked engine
includes ReportLab and the Office libraries. Cloud install/update prepares common Python
libraries at `/opt/cloud-computer/document-runtime`, read-only for task helpers. Custom Python
packages install only in task venvs. Deployment conformance creates real modern/legacy files,
renders all common formats and checks a known cached formula inside a profile sandbox. The
local conformance probe can also run as `uv run python infra/server/conformance/documents.py`.

Decisions: `docs/adr/2026-10-11-skills-load-through-the-tool-registry.md` and
`docs/adr/2026-10-11-common-documents-use-a-disposable-engine-worker.md`.
