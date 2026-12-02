# Terminal commands run headless LibreOffice

Every terminal command's sandbox now mounts `/etc/libreoffice` and `/etc/fonts` read-only, as the
graphical sandboxes already did (`2026-10-11-cloud-apps-extend-task-private-display-control.md`).
On Debian, LibreOffice's registry under `/usr/lib/libreoffice` links into `/etc/libreoffice`, so
without the mount `soffice` aborts at start in an ordinary command. That silently stopped the PDF
copy Atlas makes of every Office file it publishes, and so every such deck's and document's
preview. Both directories are public package configuration: they hold no credentials, task files,
service configuration or X authority, and stay read-only. The rest of `/etc` keeps its existing
explicit mounts. `infra/cloud-computer/conformance/office_copy.py` converts a real deck with the
command the engine sends, which an engine test keeps equal to it, so a sandbox or command change
that breaks the copy fails CI.

## Considered options

- **A conversion endpoint outside the sandbox.** Rejected: a second way to run programs on the
  cloud computer, with its own authorization, for the one thing the sandbox already does once its
  configuration is visible.
- **Rendering only in the engine.** Kept as the fallback (`artifact.preview` renders an Office
  file with no pages the first time it is asked), not the rule: the engine's memory is shared on
  the server, and the cloud computer is where the file is made.
