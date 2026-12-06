# What Atlas knows

The memory page's reads and changes: `memory.overview`, `memory.files`, Recently learned, Heard, Archived memory, edits, Forget and its markers. Moved from `atlas/api/AGENTS.md`.

- What Atlas knows reads through `memory_handlers.py` (`registry_memory.py`): `memory.overview`
  (About you, Context, Preferences and Your voice as the user's points; Facts, `business` on the
  wire, and How you sell as what Atlas remembers; Your briefs, `memory_briefs.py`: each Brief note as
  `UpdateBriefNotes:<id>` and each meetings switch that is on as `brief_meetings:<pre|post>`, which
  memory.edit, memory.remove and memory.restore change in the database, a switch having no words
  to edit) and `memory.files` (every section line by line), each line where its file's section
  puts it (`atlas.memory.sections.PAGE_FILE`): USER.md's card is About you and its ## Context is
  `context`; MEMORY.md's Facts, How you sell and Preferences. A file that can't be read leaves its
  sections null (named in the overview's `unavailable`: About you and Context, or Facts, How you
  sell and Preferences), never empty. Each line's source and time are the memory log's newest
  record writing it, followed back through the moves that carried it into these sections (a chat
  with its title, Compose, or a routine as `reader`; a line the memory upkeep learned from an
  email the user sent, `email` with its subject as `title` and whom it went to as `to`, and one
  from a Slack message the user wrote, `slack` with its `channel` (`#deals`) or whom its DM is
  with as `to`, and one from what the user wrote on their computer, read in a Glance, `glance`
  with the app as `channel` and the window's title as `title` ("From what you wrote on your Mac in
  WhatsApp" on What Atlas did), from the record's daily line, so it outlives the Glance, and as
  `computer` the one the Glance was taken on (Mac, PC or computer), once it is gone the one whose
  app records Glances, `memory_origin.py`); Facts' dropped lines are the log's too.
  Recently learned is the daily files' learnings in memory or once in it (never one still heard
  or dismissed; `key` the learning id, `said` the user's words, `file` where the line pointing to
  it lives now, its source from the memory log's record naming it), then the log's writes from
  before daily files (`said` null), newest first. A line the user adds or corrects is learned on
  What Atlas knows at the engine's clock, in their time zone. `heard` is Heard, not yet kept
  (`memory.heard.waiting`, newest first: `key` the learning id, `text` the line Keep writes,
  `file` where it goes, `said` the sender's own words it rests on, `heard_in`, `heard_from` its
  sender, `at`); Facts are never rewritten on a schedule, so `rewritten_at` and `next_at` are null. A
  line the user wrote reads as theirs (`told`, `corrected`; `kept` for one they kept from Heard);
  a line Undo put back reads as the record that first wrote it; a Facts line
  Atlas itself replaced or removed is dropped as `updated` or `removed`, never as the user's,
  and one it moved to Archived memory to make room as `archived`, with the `undo`
  (`rep_word.undo_of_archived`) that memory.restore takes to bring it back while Archived memory
  holds it.
  Every line (and How you sell's value, a Brief note, a dropped line's `to`) comes as stored,
  `text`, which names it in every change, and as `shown`, said to the user (`to_shown`;
  `memory.addressing.as_you`; `docs/adr/2026-11-03-memory-is-stored-about-the-user-and-shown-as-you.md`); What Atlas did's memory
  records show it the same way. Your voice's lines are shown as written.
  `memory.files`'s `archived` is the complete current archive across both files, newest moved first,
  with each line's original page file, source, time, `moved_at` and version-fenced `undo`. It is
  null when unreadable, never an assumed empty list. The desktop's Archived memory section uses
  it for Restore and Forget; Recently learned offers Forget even when `file` is null.
  The page's changes are `memory_edit_handlers.py` (`memory.edit`, `memory.remove`,
  `memory.restore`, `memory.add_line`, `memory.fix_line`, `memory.remove_line`,
  `memory.save_selling`, through `atlas.memory.rep_word`; `memory.keep_heard` and
  `memory.dismiss_heard` by a heard line's key, through `atlas.memory.heard`, refused as
  `changed` once it is no longer waiting) and `memory_forget.py` (`memory.forget` by the line's
  words, or any wording the line had before or after: one "don't relearn" marker for every
  wording's topic kept first, every wording purged from every store, then checked,
  `still_in` naming any store a fresh read still finds them in, Glances among them (a Glance whose
  title, address or text mentions the topic anywhere, `Topic.mentioned_in`, a one-word topic's
  word alone enough, is deleted whole, `glances.forget_holding`, and the index rewritten; one on
  a marker's topic that arrives later from the Mac's outbox is dropped by `desktop.glances`; a
  suggestion shown or picked that names it by whole words goes, and the kept day's starters and
  page suggestions are cleared, `suggestion_events.forget_holding`);
  `memory.markers`, oldest first, each with its `topics` and, for older desktops, its first as
  `topic` (`topics` may be absent from an older engine, which a desktop reads as `[topic]`);
  `memory.remove_marker`, which lifts it, all its topics at once;
  `docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md`): a refusal answers `MEMORY_REFUSED`
  with the page's word as its message (changed, full, outside, oneSentence), else why in words
  (words that read as an instruction to Atlas, or hold a service credential);
  nothing rewrites memory on a schedule, so `rewriting` is never sent.
