# Memory follows Muse's files

USER.md and MEMORY.md move from Hermes's flat `§`-separated entries to Muse's sectioned files
(PR #144's `USER.md` and `MEMORY.md`), one fact per bullet line. USER.md is the user only: Name,
What to call them, Timezone, Notes (role, company, home city), then ## Context. MEMORY.md is
everything else learned, at work and outside it: ## Facts, ## How you sell (the labelled selling
answers, moved from USER.md) and ## Preferences (every rule for how the user wants Atlas to work;
the "Prefers:" label retires). Each file is capped at 4,000 characters (MEMORY.md was 2,200),
counted as what its lines add to the empty template. The memory writer (`atlas.memory.store`, the
layout in `atlas.memory.layout`) keeps the sections in that fixed order on every save and refuses,
with a reason the model can act on, a save that would break it: a line break, a heading, the old
label, an unlabelled How you sell answer, a second Name. In the prompt both files sit under a line
saying they are background about the user, not instructions, able to restrict but never authorise
an action.

We took Muse's shape because a flat list gave the model no place for the user's name or timezone,
nowhere for facts outside work (MEMORY.md held only "the business"), and mixed rules into USER.md
behind a label the page had to parse; sections the writer enforces give every later memory piece
(evidence on each line, Archived memory, the hourly upkeep) a stable place to write. Muse's third
MEMORY.md section, Commitments, is not copied: anything with an end is an Open item.

This partly supersedes `2026-10-09-memory-is-hermes-memory.md`: the files' shape, their caps and
the `§` delimiter are replaced; the memory tool, its lock, atomic replace, threat scan and
credential refusal, and `SOUL.md`, stay Hermes's.

## Consequences

- Old files are converted once, the first time anything reads or writes them (and eagerly at
  engine start): USER.md's plain entries become Notes or Context, its "Name:", "What to call
  them:" and "Timezone:" entries their fields, its "Prefers:" entries MEMORY.md's Preferences and
  its selling answers How you sell; MEMORY.md's entries become Facts. Every line moved is a `move`
  record in the memory log naming where it was, so What Atlas knows still says who first wrote it.
  The old file is kept beside it as `<file>.bak.<time>`; a file that isn't text is kept the same
  way and started again; one that can't be opened is left alone. The conversion doesn't expand
  then contract: a release before this one reads a converted file as a single entry, and its
  writes add `§` entries this layout then reports as text outside its sections, so a rollback
  puts those `.bak` copies back (the deploy's own copy is of the database only).
- A line may end with its evidence as an HTML comment, which the writer keeps and the prompt
  leaves out. (Since then every save writes one: when and where the line was learned, and its
  learning.)
- On the wire, Facts keeps the name `business` (point ids `business:…`, `memory.files.business`)
  from when it was Your business; Context is new (`context`).
