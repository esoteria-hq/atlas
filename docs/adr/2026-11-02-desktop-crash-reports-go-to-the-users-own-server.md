# Desktop crash reports go to the user's own Atlas server

The desktop kept Electron's crash reports (minidumps of every process) on the user's computer and
never sent them, so a crash reached the developer only if the user wrote in. Now the desktop sends
each finished report to the user's own Atlas server, as Grok Bot sends its crashes to Sentry: at
launch, and ten seconds after any of its processes dies (`desktop/src/main/crash-reports.ts`).
The server keeps the newest 50 in the profile's home, `desktop-crashes/`, private to the profile
(`atlas/api/desktop_crashes.py`, `POST /client/crashes`), and the desktop deletes each report the
server kept. Signed out, offline or refused, the reports wait on the computer for the next time.

A minidump holds the crashed process's stacks and some memory around them, so it can hold a piece
of what the user was doing. It goes where the user's chats already are, under the same key, and
no further.

## Considered options

- **Sentry:** a dashboard, alerts and readable stacks for little work, but process memory would
  go to a third party; Atlas keeps its Traces in its own Langfuse for the same reason.
- **Electron's own uploader (`crashReporter` with a `submitURL`):** it can't send the desktop's
  key in a header, so the key would ride in the form or the route would go unauthenticated.
- **Keep them on the computer:** nothing leaves, and the developer never sees a crash.

## Consequences

- Reading a report needs Electron's symbols for that release (`minidump_stackwalk` or a symbol
  server); the report's name carries the desktop version that sent it.
- A report over 10 MiB is deleted unsent; Electron's minidumps are far smaller.
- The desktop's log follows the same road, but only when the user asks (Help, Send logs to
  Esoteria): its scrubbed files, gzipped, to `POST /client/logs`, kept in `desktop-logs/`, the
  newest 10 (`atlas/api/desktop_logs.py`). Credentials are masked as it is written, but nothing
  else is removed, so a sent log can hold a coding job's output, names that were on screen, window
  errors quoting what the user typed and unlabelled secrets such as a signed address's parameters.
  It goes only when the user asks, only to their own server, and Forget everything deletes it
  there, as it does the crash reports (`atlas/store/desktop_sends.py`).
- The log and unsent crash reports belong to the user signed in: signing out deletes both on the
  computer, so neither is sent under the next user who signs in there.
