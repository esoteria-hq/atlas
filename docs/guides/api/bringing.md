# What Atlas brings you

Settings' What Atlas brings you over `/ws` (`bringing_handlers.py`, contracts in
`contracts/bringing.py`; `.scratch/proactivity-lessons/spec.md`, The page).

`bringing.read` answers the whole page in one model, `BringingPage`, and every change answers it
again as it now reads, so the desktop keeps one query. A part that can't be read is `None`, never
an empty list: the Preferences when MEMORY.md can't be read, the lessons when LESSONS.md can't.

Each change saves through the code the user's word in chat goes through, so the page and the chat
can't disagree:

- `bringing.set_level`: config.yaml's `bringing:` (`bringing.save_level`), the user's Level.
- `bringing.set_writing_first`: `tools/writing_first.write`, which `SetWritingFirst` calls too.
  The page sends both fields as the user now wants them (null hours is any hour, a null number the
  level's default); a refusal is `INVALID_PARAMS` with the validation's words.
- `bringing.add_check` and `bringing.remove_check`: `tools/standing_checks.add_check` (which
  refuses a secret) and `heartbeat_file.remove`. Each takes an optional `area` (a `WorkArea`):
  a check with an area is what the user asked that area page's `Tune` to bring them, one per area,
  so adding one replaces the area's check. It is kept in HEARTBEAT.md as a line led by the area's
  name and Tune's mark ("- Marketing (Tune): Watch Fieldline's pricing page"), so the round runs it
  and the Decision model reads it like any standing check, area included. `standing_checks` lists
  each check's words without that lead, with its `area` (null for one with none). Only that mark
  makes a line an area's: a check the user typed as "Sales: send me weekly numbers" is no area's,
  and saving Sales' Tune leaves it.
- `bringing.remove_lesson`, `bringing.correct_lesson` and `bringing.undo`: LESSONS.md's one writer
  (`memory.lessons.edit` and `undo`) with `by="page"` and `update_lessons.forgotten_in`, the chat
  tool's own check of forgotten topics. A line is addressed by its stored words
  (`BringingLesson.words`); the user's correction, typed over the line shown to them as "you", is
  stored about "the user" (`addressing.in_its_voice`). A `LessonsRefused` is `INVALID_PARAMS` with
  the page's words for its reason (`_SAID`), never the writer's, which name the file.

The week is the last seven days on the engine's clock: `cards_log.numbers` over
`cards_log.lines` (brought, seen, acted on, dismissed), and `lessons.history` since then, newest
first, each change `undoable` unless it is an Undo or was undone already. The Preferences are read
only; What Atlas knows changes them.

No method here is a followed page: an open page doesn't redraw when the chat changes the same
settings, and reads them again when it next opens.
