# Teach Atlas

Demonstrations: the recording of the task's display, its page log, Finish and Delete, and the Screen's routes. Moved from `cloud_computer/AGENTS.md`.

- `teaching.py` is a separate explicit human observer; ordinary Take over stays private. It
  excludes automation and renews the owning execution lease while ffmpeg grabs the task's own
  display (x11grab, 15 fps, H.264, silent, at most ten minutes) as Grok Bot's teach recording
  does, with no screen checks, and logs the pages the task's browser is on
  (`docs/adr/2026-11-02-teaching-records-the-screen-as-grok-bot-does.md`). The video stays
  privately in `demonstrations/` until Finish (Stop recording), which SIGINTs ffmpeg once and
  publishes `demo.mp4` with `session.json` (times, page log) to `~/teach-sessions/teach-<UTC>-<uuid>/`
  in the home folder, its path in the answer's `session`; Delete (Discard) removes both. Its start
  gives the task to the user, and every answer says who holds the task (`control`), so the engine
  hears it at once (`.scratch/state-machines/issues/14-cloud-computer-state.md`). Disconnect,
  a control change and task deletion end the recording without resuming it. One still
  recording when the service stops, or found so at its start after a crash, is dropped
  (`cancelled`, its video gone), as Grok Bot drops the one its host stops; that drop, and a
  Delete with `give_back` (the engine's restart dropping one it cut off) of one still recording,
  give the task back to Atlas unless control switched since its start. The user's Discard, a
  plain Delete, only removes the recording, as Grok Bot's does: the user keeps the task until
  their Hand back, as after Stop.
  `screen_routes.py` owns the existing Screen/VNC routes and the hooks that end a recording on
  disconnect or a control change; `teaching_routes.py` owns retained status, finalization and
  deletion. Retained requests cannot allocate a display. Raw deletion is idempotent and follows encoder shutdown.
