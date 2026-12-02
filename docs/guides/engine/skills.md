# Skills and Teach Atlas

Product skills, native documents and Drive files, and how Teach Atlas learns a task from a recording. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

Product skills use `atlas.skills` for bounded local packages/state and the tool registry for
loading and the skills of a task folder's GitHub checkouts (`tools.skill_sources`). Native documents run in a disposable worker; checks
and PDF previews are retained by `atlas.store.document_checks` beside Published files; a published
spreadsheet's, document's or deck's Drive file and each account's Atlas folder by
`atlas.store.drive_files` (`docs/adr/2026-10-21-office-files-live-in-the-reps-drive.md`), its
preview and Download read as it is now (`connections.drive_reading`, `docs/guides/api/published-files.md`), a
follow-up change made in that same file (`tools.drive_follow_ups`, `tools.drive_replacing`,
`docs/guides/tools/published-files.md`). Current
behavior:
`docs/specs/2026-10-11-atlas-skills-and-file-creation.md`.

Teach Atlas works as Grok Bot's teaching does (`.scratch/teach-like-grok-bot/spec.md`): the cloud
computer records the task's screen, and Stop recording starts Atlas's turn in the demonstration's
chat on the user's message "The recording is finished. Learn the task from it.", where the
learn-from-demonstration skill watches the video, saves the skill and deletes the recording. A
recording never resumes after a restart: one a restart of the engine or the cloud computer cut
off is discarded, Atlas learns nothing from it, and the task it gave the user goes back to Atlas
unless the user took it over since (`api/teaching_processor.py`). Discard recording only deletes
the recording, as Grok Bot's does: Atlas is told nothing and the user keeps the task until their
Hand back.
