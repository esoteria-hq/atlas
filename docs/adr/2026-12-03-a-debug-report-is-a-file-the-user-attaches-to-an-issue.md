# A debug report is a file the user attaches to an issue

Status: accepted (2026-12-03). Amends
`docs/adr/2026-11-02-desktop-crash-reports-go-to-the-users-own-server.md`.

Help, Send logs to Esoteria sent the desktop's log to the user's own Atlas server for Esoteria to
read. Atlas is now open source and self-hosted: the engine runs on the user's Mac, so that server
is the user's own engine, and no developer ever read what it kept. Help, Save a debug report…
(the tray's menu off a Mac) replaces it. The user saves one zip and attaches it to a GitHub issue,
whose bug report form asks for it (`.github/ISSUE_TEMPLATE/bug_report.yml`).

The engine builds the report (`atlas/debug_report.py`, `POST /client/debug-report`), since it can
read the chat's Trace, its own log and the crash reports, and the desktop posts it its log. The
report holds README.txt (what it is, the version, what's in it and what isn't and why), the Trace
of the open chat's newest runs, up to about 10 MB, as text and JSON when the user includes the
chat, the desktop's log, the tails of
the engine's, Atlas's Chrome's and the installer's logs, and how many crash reports came in
the last two weeks and when the newest did. Every text part has the key file's values and credential shapes masked
again, and the user's home folder written `~`, since its name is usually theirs, and the zip stays under GitHub's 25 MB attachment limit. The engine keeps nothing.

## Considered options

- **Keep sending to the user's own server:** right when Esoteria ran that server, and pointless
  once the server is the user's own engine.
- **Send to a server Esoteria runs:** a debug service to run and secure, and a user's chat
  leaving their Mac with no chance to read it first. A public issue at least shows them what goes.
- **The desktop builds the zip:** it would have to read the database and the engine's log
  folder itself, and a desktop pointed at another engine (a development server) would read the
  wrong ones.

## Consequences

- A Trace was only for Admins; now a user can save their own chat's into a report. It holds the
  user's messages, the model's answers and every tool's output (emails, records, pages), and the
  masking removes only known secrets. So the chat goes in only when the user says so, and both
  the dialog and README.txt say that GitHub issues are public.
- Crash reports still go to the user's own engine at launch, as the amended ADR says, and stay
  there: the report only counts them. A minidump holds a piece of the process's memory that
  can't be masked, and a binary file is one the user can't read before posting it in public. A
  developer who needs one asks that user for it.
- On Linux the engine and Atlas's Chrome log to systemd's journal, which the engine doesn't read;
  README.txt says how to get it.
- `trace_view` moved down an import layer, below the API, so the route can render a Trace.
- Forget everything still empties the `desktop-logs/` folder an older Atlas kept.

## Amended 2026-12-06: the chat goes without its words unless the user adds them

Include this chat now puts in what Atlas did in it without its words: each model call and tool
by name, when, for how long, what it cost and any error (`trace_view.outline`). Its messages,
Atlas's answers and what Atlas read for it (emails, pages, records) go in only when the user
presses Include its words too, and README.txt says which the report holds. A report goes on a
public issue, and the first button of a dialog is the one pressed without reading, so a chat's
email text never goes by default.
