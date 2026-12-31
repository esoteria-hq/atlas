# Memory

The Memory page. Moved from `desktop/AGENTS.md`.

- Memory (`app/memory/`), in the rail's account menu: the short overview by default
  (`MemoryOverview.tsx`: You and how you work (About you, Context, Preferences and Your voice),
  What Atlas remembers and Your briefs (each Brief note, and
  a switch that briefs only meetings with someone outside the user's company, which has Forget
  but no Edit), each line tagged with its section's name on Everything Atlas knows, so a section
  and its count mean one thing on both pages; Edit and Forget with Undo in place,
  Remember, Find, and Memory file details), and the memory files a section at a time on a
  section's tab (`FileDetails.tsx`, its sections in `FileSections.tsx` and `LineSections.tsx`),
  which a link naming a section opens. The sections follow the engine's files: About you and
  Context (USER.md), Facts (`business` on the wire; its header says when the hourly memory
  upkeep last looked and looks next, "Rewritten 9:30 am · next 10:30 am", `rewriteWords`; under
  Dropped, a line Atlas moved to Archived memory to make room has Undo, `memory.restore` with the
  line's `undo`), How
  you sell and Preferences (MEMORY.md),
  then Your voice and Recently learned (the header's count of lines is every section's but
  Recently learned and Archived; what is new this week is Recently learned's lines and a voice
  learned this week, `thisWeek`), under which Heard, not yet kept lists what Atlas heard
  about the user in someone else's message, each with who said it, where and their own words,
  with Keep and Dismiss (`LineSections.tsx` `HeardRow`); Everything Atlas knows opens on About you.
  Every line of USER.md and MEMORY.md has Remove (struck in place, or in the toast, with Undo)
  and Forget (`ForgetLine.tsx`).
  Recently learned offers Forget even after the fact leaves active memory. Archived memory is
  its own section (`ArchivedSection.tsx`), covering every section of both files, beyond Facts'
  short Dropped list; it shows 50 at a time with Show more, Restore and Forget on each row.
  Forget first says it has no Undo and keeps only a short marker of
  the topic, then forgets the words everywhere, and says "Forgotten everywhere" only when the
  engine's check found them nowhere, else which stores still hold them. Don't relearn
  (`DontRelearn`, at the end of the overview and of Everything Atlas knows, only when there is
  one) lists the markers, one per Forget showing every wording's topic ("Lives Mumbai, Lives
  Pune"), each with Remove
  (`docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md`).
  Both read and change the engine in every build
  (`api/engine-memory.ts`: `memory.overview`, `memory.files`, and `memory.edit`, `memory.remove`,
  `memory.restore`, `memory.add_line`, `memory.fix_line`, `memory.remove_line`,
  `memory.save_selling`, `memory.keep_heard`, `memory.dismiss_heard`, `memory.forget`,
  `memory.markers`, `memory.remove_marker`); a part it couldn't read is named on the page. Every
  line is drawn, labelled and announced in the words the engine shows the user (`shown`, said to
  them as "you") and named in every change by its stored words (`text`, `ShownLine`); Edit starts
  from the shown words and the engine stores them back about the user
  (`docs/adr/2026-11-03-memory-is-stored-about-the-user-and-shown-as-you.md`). The people and
  companies the user's documents name are the LLM wiki's, which the app never shows (old Atlas's
  Knowledge, its topics and its kept pages are gone). What every part draws with (rows, the
  find box, a struck line with Undo, cites, kept words) is `memory-parts.tsx`; where a line came
  from and the rest of its words are `memory-words.ts` (a chat by its title, the user's own word,
  or the user's email by whom it went to and its subject, "your email to Priya Shah “Re:
  Pricing”", their Slack message by its channel or whom its DM is with, "your Slack message in
  #deals", or what they wrote on their Mac (a Glance) by its app and window, "what you wrote on
  your Mac in WhatsApp “Dana Reyes”"; How you sell's labels are the engine's `SELLING_LABELS`); saved selling answers preserve newlines and wrap long unbroken tokens within
  their value column so the edit button remains separate. The line editor and the add box are
  `MemoryEditors.tsx`. Section add boxes
  refuse blank/whitespace submissions, including Enter; their action stays disabled until text
  is present and the engine can take it. A refused change rejects with a `MemoryRefusal` (`api/memory.ts`) that each
  change words as old Atlas did (the engine's refusal is its error's message). A question typed in
  a box that keeps lines is asked about Memory instead (the page's box shares its asks through
  `PageAsk`'s `asking`), or, where Atlas doesn't answer the page's asks, starts a chat with it
  (`useMemoryQuestion`). Words typed in Memory's
  boxes are kept in the unsent store while the user goes elsewhere. ⌘K lists What Atlas remembers
  and each section.
