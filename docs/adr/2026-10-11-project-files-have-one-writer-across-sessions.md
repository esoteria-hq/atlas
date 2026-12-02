# Project files have one writer across sessions

Selected sessions attach to a named Project whose files outlive any individual session, while browser sign-ins, Screens and private task files remain task-owned. Allow one task to edit Project files at a time, with other tasks able to read or work privately, because sharing a writable folder across concurrent shells and graphical editors would allow silent overwrites. Enforce ownership at those write boundaries and fence stale writers before admitting another; session deletion detaches the session, while Project and published-result deletion are separate explicit operations.

Superseded by `2026-10-31-one-home-folder-on-the-cloud-computer.md`: Projects are dropped. Every task shares one home folder on the cloud computer, and a file hold lets only one running task change a file at a time.
