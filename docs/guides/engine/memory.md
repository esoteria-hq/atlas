# Memory

USER.md and MEMORY.md, their layout and evidence, daily files and Heard, the cap and Archived memory, the memory upkeep, the memory log, the user's own changes, Forget, and Your voice. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

- Memory: `atlas.memory` owns `$ATLAS_HOME/memories/USER.md` and `MEMORY.md`
  (`paths.user_file()`, `paths.memory_file()`) and imports nothing of Atlas but `atlas.paths`,
  `atlas.credential_values` and `atlas.credential_shapes`. They are Muse's files (`docs/adr/2026-10-30-memory-follows-muses-files.md`),
  laid out by `memory.layout`: USER.md is the user's card (Name, What to call them, Timezone, Notes)
  then ## Context (a name is kept only as the user stated it, `memory.stated_name`: UpdateMemory
  needs their words as `users_word` in their own chat or discussion of a card, and the upkeep drops an inferred one; the
  words must name the user themself, "I'm Dana", "call me Viv", little but the name, or a sign-off,
  never only mention it, "Draft a reply to Dana"); MEMORY.md is ## Facts, ## How you sell (lines starting with a `SELLING_LABELS`
  label) and ## Preferences; one fact per bullet line, each section's lines in the order written,
  the sections in that fixed order (an indented line under Notes is a note whatever it starts with, "**Role:** …" included: only an unindented line is a card field). A `layout.Line` is its section, its words (a card field's and
  a How you sell answer's starting with their label, "Name: Dana") and its evidence, an HTML
  comment at the line's end (`memory.evidence`: `on=2026-10-30 in=chat by=you learning=lrn_…
  message=41 at=10:04:31+05:30`, plus `earlier=` the learnings of values it replaced, and
  `how=inferred` on a line the memory upkeep read from what the user said rather than what they
  said outright; `at` is the time of day it was said with its offset, absent on a line kept before
  Atlas kept the time) that the
  writer keeps and the prompt shows in words, "(you said in chat, Oct 30, 2026)", "(inferred from
  what you said in chat, …)", its ids left out. Every save that
  adds or rewrites a line (`memory.learnings.attach`) also writes a learning to that day's daily
  file (`memory.daily`, `paths.daily_file(day)`: `memories/daily/YYYY-MM-DD.jsonl`, the day the
  user's, one JSON learning a line, split at "\n" alone (`memory.files.records`, as the memory
  log and Archived memory are, since a record keeps U+2028 raw; an append starts its own line, `files.append_records`, so a record a crash left half-written never takes the next with it): id, the learning, its file and section, the user's words or
  message bounded to 2,000 characters with service credentials and key shapes masked, where (chat, compose,
  card_discussion, email, slack, what_atlas_knows, glance), message and session ids, when, status
  you_said, heard, handed_to_rolodex, or handed_to_upkeep then taken_by_upkeep for what the
  Rolodex reading handed over, which also keeps the email's `to` and `subject`, or the Slack
  message's `channel` or the `to` of its DM; a Glance's learning keeps its `app`, `title` and
  `url`, the Glance's id as its message id), under the
  writer's lock and before the file itself; the
  memory log's record names the learning (`learning`). What a save is learned from is the
  `MemoryStore(said=)` callable, asked at each write: a run's (`harness.memory_said`) is the user's
  newest message in the work's root session, picked by code, never quoted by the model, with
  where its words started it and the engine's clock in the user's time zone. Work someone else's
  message started (a Wake-up, a round, a routine's run, news Atlas carries into a chat) never
  writes USER.md or MEMORY.md: its `said` is the message the run began with, status `heard`,
  where from the change's observation (email, slack, message, else atlas_work; `mac_files` when
  the words saved are in a file the run read on the user's Mac, `heard_words.read_in_a_mac_file`,
  never someone else's; `atlas_work` from nobody when they are in no message Atlas carried in, only a tool's result, `heard_words.carried_in`) and `heard_from` its sender (`observations.sender_of`; on one bounded line, and nobody when the name holds a threat pattern, `evidence.sender`), with no words of its own (that message is Atlas's notice
  of the change); the writer refuses its writes (`store.NOT_THEIRS`) and the tool's adds become
  Heard, not yet kept, each quoting the other person's words the save names (`tools.heard_words`) (`memory.heard`: `hear` under the writer's lock,
  `waiting`, then the user's `keep`, which adds the line through `change_for_rep` with evidence
  `by=heard from=…` pointing to the heard learning, now `kept`, logged `kept`, or `dismiss`,
  logged as a `dismiss` record with source `dismissed`;
  docs/adr/2026-10-30-who-may-change-memory.md). A user's line added or corrected on What Atlas
  knows is learned `what_atlas_knows`. Daily files
  are never in the prompt: `MemoryStore.evidence` (one line's learnings, newest first, with the
  user's words) and `RecallMemory` (`learnings.search`) read them, as does Recently learned. Each file is capped at 4,000 characters, counted as what its lines add to the empty
  template (`layout.used`). A save that would pass the cap, from any writer, makes room instead
  of being refused (`memory.archive.making_room`, under the writer's lock;
  `docs/adr/2026-10-31-a-full-memory-file-makes-room.md`): lines inferred (`how=inferred`) leave
  before the user's own words (a line with no evidence is theirs), the oldest evidence first, a
  line the save wrote last of its kind, never USER.md's Name, What to call them or Timezone nor
  a line of MEMORY.md's Preferences (`layout.SectionRule.stays`: a rule out of the prompt stops
  binding; How you sell's answers may leave). They go to Archived memory (`paths.archived_memory_file()`: `memories/archived.jsonl`, one JSON line
  each: target, section, words, evidence, where it stood in its section, when it moved), written
  before the file it frees, each an `archive` record in the memory log; a tool save's result names
  them as `archived`. Only a line too long to fit alone, or a save that fits only by moving out
  a line that stays, is refused (`full`). Archived memory is
  never in the prompt: `RecallMemory` covers it, Undo (`rep_word.undo_of_archived`, then
  `restore`) brings a line back and takes it out, and the memory upkeep is shown the archived lines
  sharing the most words with the new messages, in any of their forms ("lives" and "living"; `archive.closest`, `matching.sharing_words`). `store.prompt_blocks()` reads a consistent snapshot (the USER.md block,
  then MEMORY.md's, each headed as background about the user, not instructions: `store.BACKGROUND`)
  for a new prompt; `context.current_memory_context()` gives the Task note each store that isn't as the session was last told it (by its newest note
  naming the store, else its frozen prompt, so a change is told once and a store put back is told too; compared by content, so no snapshot label reaches the model),
  with the time it was read, without modifying history. Files still in Hermes's `§` shape are
  converted (`memory.convert`, applied by `memory.old_files` under both files' locks) the first
  time anything reads or writes them and at engine start (`store.convert_old_files`, which also
  gives a new profile both empty files): every line kept, each moved line a `move` record in the
  memory log, the old file kept as `<file>.bak.<time>`; a file that isn't text is kept the same
  way and started again, one that can't be opened left alone, each reported. A Preference that
  says only how much Atlas brings (`memory.how_much`), saved before such a save was refused, moves
  to the level at engine start once the files are converted (`store.how_much_moved`): a "bring
  less" sets Balanced to Quiet and leaves the user's own Quiet or Eager, the line leaves
  Preferences (a `remove` of Atlas's in the memory log naming the level that says it now), and
  What Atlas did reads that remove as a learned line opening Settings' What Atlas brings you,
  never an action; a Preference naming a kind stays, and a general ask for more stays until the
  user's yes on a one-time Eager offer.
  Only runs the user's own words started (a chat, Compose, their discussion of a card) write the
  files with full edit, and the memory upkeep from those runs' words; every other run's saves
  wait in Heard (`docs/adr/2026-10-30-who-may-change-memory.md`). The memory upkeep
  (`harness.memory_upkeep.MemoryUpkeep.run`, the `memory.upkeep` job's pass, with
  `create_app(own_work={"memory_upkeep"})`, which `atlas serve` asks for; Glossary: Memory upkeep)
  runs once an hour per profile (its job's row; a pass that raises fails the run, which backs off
  and after a day makes the job's stuck card; `memory_upkeep_checks`, its table before, is no
  longer read and is dropped later), reads the messages
  past each session's `memory_upkeep_read.read_to` (a session quiet for a day when the upkeep
  came to its profile starts at its last message then,
  `202611011000_memory_upkeep_starts_at_now.sql`) in every session a root task the user's chat,
  Compose or card discussion began (the user's own words, never Atlas's carried in, and Atlas's
  replies as context: what a SendToUser call sent or the words a run ended on, never those it kept
  to itself, the first 1,000 characters of each, which is all a reply takes of the pass;
  40,000 characters a pass, the rest next hour) and up to 30 daily lines the
  Rolodex reading handed over (`memory.handover.waiting`: status `handed_to_upkeep`, the user's
  own words in an email they sent or a Slack message, sent as `from_the_users_own_messages`), and
  the Glances past its own mark (`memory_upkeep_glances.read_to`, a Glance's `seq`, read through
  `glances.since` 40,000 characters a call, the pass calling again until caught up or it has
  made 8 calls (`GLANCE_CALLS_A_RUN`, so a run ends inside the 15 minutes it may take), the next
  hour's run carrying on; Forget
  everything keeps the mark, as a `seq` is never reused), and
  with no new user message, none of those and no new Glance makes no model call; nor does a pass
  that finds a memory file unreadable or holding text outside its sections
  (`store.holds_text_outside`, which every write refuses), which marks nothing read. It never reads
  the inbox or Slack, and the reading never
  reads the chats (`docs/adr/2026-10-31-each-source-is-read-by-one-job.md`); both read Glances,
  each for its own side (`docs/adr/2026-11-05-both-hourly-jobs-read-glances.md`). Otherwise one side
  call at the `memory_upkeep` effort (task `memory_upkeep`, cache scope `memory_upkeep`) answers
  with structured learnings (kind, section, scope, change, line, replaces, the user's words,
  message id, inferred, and for another person `about` and `about_kind`). Code keeps a learning
  only when its words are in that user message (a string id: in that handed-over line, learned
  from its email, `harness.memory_handovers.said_in`, inferred when the answer says so; or in that Glance's text, still kept, a
  learning about the user alone: never `heard` nor `about_someone_else`, so nothing from a Glance
  waits in Heard or leaves a Rolodex note, and no spending limit applies) and it names nothing
  the user said to forget, in its line, its words or whom it says it is about (`rolodex_forgotten.named_in`; the model is also sent the "don't relearn" markers), nor is its line one the user took out with Remove after saying its words and hasn't put back, or on that line's topic (`memory.upkeep.taken_out`: `log.removes_standing`, a `remove` stored `forgotten` that neither Undo nor a later save wrote again, against when the words were said; what the user says after the Remove is learned as usual, and `apply` checks again under the writer's lock, outcome `taken_out`),
  leaves a Rolodex note (`left_by="upkeep"`, once per subject, kind, claim, message and words,
  `rolodex_notes.left_already`) for each about someone else it names, and applies them through
  `memory.upkeep.apply`, which checks the same again (`forgotten=`, under the writer's lock for a
  line it writes) and leaves such a learning out as `forgotten`: every learning a daily line, but a
  retirement, which the memory log alone keeps
  (status you_said; heard for what someone else said about the user, through `heard.hear`;
  handed_to_rolodex for another person); handed-over lines are marked `taken_by_upkeep` after,
  and never count as known (`memory.handover.HANDED`), so the move in happens once; only scope
  `always` enters the files (about_user to USER.md, fact to Facts, or to How you sell when its line starts with one of its labels, which the prompt lists, preference to
  Preferences whatever section it named), through `store.change_for_rep` with `source=None` and
  the source session; an update or retirement obeys `upkeep.may_change` (words said before the line's, by the
  moment each was said, the evidence's `at`, whatever the source and whatever day the user's time
  zone made of it, never change a line: the
  user's edit on What Atlas knows outlasts the chat message the upkeep reads an hour later, and
  their chat correction the email they sent that morning, handed over after; a line with no `at` is ordered by its day, and that day,
  or at the same moment, by the profile's message ids; an inferred learning never changes a
  line the user said outright), a one-value field or How you sell answer is updated rather than
  doubled, an update whose `replaces` names a line in Archived memory instead brings it back
  updated (its evidence and learnings kept, under the same rule) and takes it out, and a learning
  whose source, words, section and fact were already committed is known. Daily records precede
  memory writes, so completion is proved by the learning id in the file, Archived memory or
  change log; an archived replacement also requires its old active value to be gone. A retry
  finishes archived-value cleanup and reuses its daily record. Distinct facts from one quote are
  independent learnings.
  Active and Archived memory share a fact identity within a target: its exact words, not a
  similarity guess. Every writer removes active duplicates and superseded archived values after
  the active write commits (`archive.prepare`, `archive.reconcile`): staged hashes in the archive
  finish interrupted cleanup even before logging, and engine startup repairs old duplicates
  (`docs/adr/2026-10-31-archive-retirements-follow-the-active-write.md`). Explicit re-saves keep
  archived evidence; the upkeep leaves a
  repeated archived fact archived. Tool edits and batches resolve across both places and reject
  ambiguous matches (`memory.batch`). Archive Undo is fenced to its archived version, so an old
  token cannot revive an updated fact.
  A new one-value answer also supersedes archived answers to that field (`layout.same_field`),
  even when the new answer itself must stay archived. The upkeep checks the conflict rule
  against archived answers before accepting a new value.
  Progress is recorded after the learnings are applied, so a pass that dies is read again and
  adds nothing twice. Atlas in chat still saves straight away; the upkeep catches the rest. `MemoryStore`
  is how the
  `UpdateMemory` writes (file lock, atomic replace, layout check, threat scan (`threats`, its `memory` scope: each pattern anchored to what makes it an attack, so an ordinary sales line passes), credential refusal (a value Atlas configured or saw, or a key by its shape, a pasted GitHub token, Stripe key or AWS key id among them: `memory.credentials`, which Heard and the user's own changes check too);
  `add` and `replace` take a section, else the words' label places them, else Notes or Facts); a
  save that breaks the layout (a line break, U+2028 and every other break `splitlines` splits at
  included, a heading, the retired "Prefers:" label, an unlabelled
  How you sell answer, a second Name) is refused with what to do instead. Under the same lock it
  appends each change to the memory log (`memories/changes.jsonl`, `paths.memory_log_file()`:
  target, add/replace/remove/move/archive/dismiss/forget, text, what a replace overwrote or where a
  move came from (`was`, `moved_from`), the session whose run wrote it, the user's word as `source`
  (told, corrected, forgotten (a Remove's stored name), undone, kept, dismissed; None for Atlas's
  own), time; `log.writer_of` follows a line back through its moves). The log keeps every change,
  however large; the user's Forget (`memory.forget`, below) rewrites the records about the words
  as `forget` records (id, time and file, nothing else), and Forget everything (`forget.forget_all`)
  deletes it with the files' lines,
  Archived memory, the daily files and their `.bak` copies (also kept when a write found text outside the sections). The user's own
  changes on What Atlas knows are `memory.rep_word` (a line found by its point id or its file and
  words; Remove (`remove`, `remove_line`) and correct answer with an undo that puts it back
  exactly, in its section; a line corrected to what another line already says is taken out, and
  a How you sell answer is one line of the layout like any other),
  through `store.change_for_rep` (the same locks, layout, each new line one line of it, caps, threat scan, credential check and
  Vault check; refused as `MemoryRefused`: changed, full, outside, oneSentence, unreadable,
  blocked, credential, inTheVault, vaultShut); the line itself is the fence, so a change elsewhere never refuses the user's.
  Memory is stored about "the user" and shown to them as "you" (`memory.addressing`: `as_you` for
  what a page shows, `in_its_voice` for new words for a line, read back from "you" only when the
  page showed the line that way, the verb right after its subject agreeing either way wherever
  the subject stands and a later "you" of a sentence about the user read back as "they"; `docs/adr/2026-11-03-memory-is-stored-about-the-user-and-shown-as-you.md`). What
  Atlas knows names a line's file by `memory.sections.PAGE_FILE`: about (the card), context,
  business (Facts, its wire name from when it was Your business), selling and preferences. `memory.your_voice` is
  `memories/YOUR_VOICE.md`, the user's voice (its modification time is when it was learned, on the
  engine's clock): the `GetUserVoice` tool reads it fresh on every call (never the prompt), and the
  calendar offer's side call takes its `prompt_block()`. The user
  corrects a voice line or takes one off in place (`correct`, `take_off`, `put_back`), the time
  learned kept; their word (`paths.your_voice_word_file()`) holds through every `save`, which
  leaves out lines they said aren't them and keeps the ones they wrote.

- Forget (`memory.forget`, `api/memory_forget.py`;
  `docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md`) finds every wording the
  line had, following the memory log back and forward from the one forgotten through the line's own wordings alone (`memory.forget.of_line`),
  and keeps one "don't relearn" marker for all of them first (a `topic` mark in
  `rolodex_forgotten`, `keep_marker`, holding each wording's label `forgotten_topics.topic_of`
  makes, the line's telling words, at most four, a label set aside only when it is a card field's or
  a How you sell field's own; `Topic.holds` says a text is on it, holding most
  of them, each as a word of its own in one of its forms ("moved" for "moving", never "Daniel" for
  "Dan"); a one-word topic is a line saying no other telling word, one pattern for memory and the
  Rolodex, `Topic.line_pattern`), then `memory.forget.purge` takes every wording and every line on one of their topics out of USER.md,
  MEMORY.md and their `.bak` copies, Archived memory, LESSONS.md with its change log and copies
  (`memory.lessons.forget_holding`, under the lessons file's own lock, taken last), the daily files (Heard among them; a learning
  that stays has what is forgotten emptied from where it came from: who said it, an email's subject, a
  window's title, `daily.forget_holding`) and, last, the memory log under the
  writers' lock (a Forget run again also takes every topic its marker kept, `Forgetting.with_topics`,
  so one a store stopped halfway is finished by the next), `rolodex_forget.forget(patterns=…)` out of the Rolodex and its History, and
  `rolodex_notes.forget_holding` out of the notes, and `glances.forget_holding` deletes each Glance
  that mentions it anywhere (`Topic.mentioned_in`: a window says many things, so a one-word
  topic's word is enough; the full-text index rewritten, so no trace of the words is left),
  `suggestion_events.forget_holding` deletes each suggestion shown or picked whose label, ask or
  place names it by whole words and clears the kept day's starters and page suggestions, which
  are written again on their next read (an UpdateRolodex forget does the same for what it
  forgets, `rolodex_forgets.keep_out`), and
  `desktop.glances` drops one on a marker's topic that arrives later; it answers with the
  stores a fresh read still
  finds them in (`still_in`). Every reader of `rolodex_forgotten` refuses the topic from then on
  (`UpdateMemory`, the upkeep, `rolodex_pages.write`, the Touches), and Forget takes the line out of what sessions were shown of memory (`harness.conversation_notes.forget_shown`: each stored Task note's copy of changed memory loses it, `context.without_forgotten`, and a session whose frozen
  prompt holds it has its prompt built again from memory as it is now, as a compaction builds it, `still_in` naming "open chats" when a prompt still holds it after; the chats' own messages stay); a turn going then finishes on the prompt it began with and is told once in its Task note not to use it
  (`rolodex_forgotten.topics_in`, `memory.context.current_memory_context(forgotten=…)`).
  Undo also checks the markers, so an old Remove's undo cannot restore forgotten words; a line the
  user adds, corrects, answers or keeps on What Atlas knows on a marker's topic is their own word:
  it is kept and lifts that marker (`api/memory_edit_handlers.py`). A topic
  without word stems matches its literal line only.

- LESSONS.md (`paths.lessons_file()`, Glossary: Lesson; .scratch/proactivity-lessons/spec.md) is
  `atlas.memory.lessons`: what Atlas noticed from what the user did with the cards it brought
  unasked, three sections in a fixed order (Bring less or quietly, Keep bringing, How to bring
  it), one lesson a line of at most 200 characters with its evidence in a comment at its end
  (`since checked seen acted dismissed cards by`, by review, chat or page), shown in words, "(5
  seen, 0 acted on, since Nov 3)". The file is the record. Every write is `lessons.edit` (a batch
  of `Add`, `Replace`, `Correct`, `Remove`, all or none) or `lessons.undo`, under the file's own
  lock (not memory's snapshot lock: the hourly upkeep never waits on it), with an atomic replace:
  it refuses a line breaking the layout, a threat, a credential, words on a "don't relearn"
  marker's topic (the caller's `forgotten`), a second line with the same words (a line's words
  are its address), an unknown section, an add or evidence from anyone but the review
  (`review_only`), a review's line saying again what the user took out after the review read the
  file, so a Remove made during its model call stands (`removed`), a write past 3,000 characters counted as memory's cap is (`full`, unless it
  frees room), and new words that can't read right both to the model and on the page, where
  `as_you` shows "the user" as "you" (`voice`): an instruction bringing the user something ("Bring
  the user ..." reads "Bring you ...") or a "they" for the user that `as_you` can't tell is them.
  A line reads right as what the user does ("The user leaves CI failure mail from GitHub
  alone.") or with the kind of card first ("Podcast guest invitations: bring them quietly; the
  user left all five."), where `as_you` keeps a "them" that a sentence's earlier plural can mean.
  Words a line already holds are never refused, so a review keeping an older line still can.
  Live, the page showed "Bring you drafted replies ... rarely; they left or dismissed all five."
  Each change goes first to its log (`paths.lessons_log_file()`,
  `memories/lessons.jsonl`: id, at, op, the line and its section and evidence after and before,
  by, why, an Undo's `undoes`, a removed line's `index` and `below`), synced, so Undo puts a line
  back exactly and `lessons.removed_by_user()` lists the words the user took out still standing
  (a Remove, a correction's words before, an Undo of the review's add or update). An edit
  the file already shows logs nothing, so a review run again ends the same. Text outside the
  layout is copied to `LESSONS.md.bak.<time>` and the write refused. A line lapses 35 days after
  its last check (`Lesson.lapsed`, the one rule): runs stop reading it at once, whether or not a
  review has run to remove it, and the user's Undo of the review's Remove puts it back checked
  that day. Runs of Atlas's own work read it in their first Task note (`harness.lessons_note`),
  and a run reusing a session (a Comeback, a resumed Open item session) again whenever the lines
  differ from what it was last told, told once that none is left when the file empties, as it is
  told once of the user's move back to Balanced; the Settings page's What I noticed lists the
  same lines (`lessons.live`), a lapsed one left out; the chat reads, removes and corrects it with `UpdateLessons`; the weekly Lessons review
  (`api.lessons_review`, the proactive-work guide) is the one writer by `review`.

- Your voice is learned by `atlas.your_voice.learn.YourVoice` (Glossary: Your voice): the user's
  own words from their newest sent mail (quoted history cut, the same words sent again read
  once) and, after them, Atlas's newest email and Slack drafts whose words the user changed
  before they were sent, each before and after (`store.approvals.sent_after_edits`:
  `proposed_payload` against `payload`, at most 10), described by one side call at the
  `memory_upkeep` effort, recorded as task `GetUserVoice`. The call answers in strict JSON: `lines`
  (the habits, saved; none when the mail is too thin to show one, and then nothing is saved) and
  `note` (what it would say about its sample, never saved); lines naming an address dropped. It runs on the app's loop: at once when a mail account is connected
  (`YourVoice.connected`, however fresh the voice; once more after a learning still going), and
  on the engine's start, any other connection and each `prompt.submit` and `compose.submit` once
  the voice is missing or 30 days old and a mail account is connected; one at a time, and a due
  one not again within the hour after a try.
