# Memory is stored about the user and shown as you

Memory lines are written the way Grok Bot writes them ("The user's name is Ian";
`~/code/grok-re/system-prompt/memory/MEMORY-FROM-CODE.md`), and the model reads them that way
every turn. The 2026-11-03 verification found What Atlas knows showing them to the user as
written: "The user prefers short emails." The developer decided (decision 7 in
`.scratch/verification-2026-11-03/spec.md`) that storage stays in the third person and only what
the user sees changes.

The engine's view layer turns each line into the second person (`atlas.memory.addressing.as_you`)
and sends it as `shown` beside the stored `text` on every line What Atlas knows reads, a Rolodex
page's body (`shown_body`) and What Atlas did's memory records. The stored words still name the
line in every change, so Remove, Forget and Undo never depend on the conversion. New words for a
line are read in the voice the page showed it in (`in_its_voice`): an edit of a line shown as
"you" is stored with "you" read as the user again ("The user prefers long emails."); a line the
user adds, or one never shown as "you", keeps their words as typed, since there "you" is Atlas
and "I" is the user, as in anything they tell Atlas.

## Considered options

- **Store memory in the second person:** the model would read "You prefer short emails." in its
  own prompt as being about itself.
- **Convert in the desktop:** the reverse conversion an edit needs would sit in the app while the
  engine owns storage, so the two halves of one rule would live in two languages.
- **Store what the user types, unconverted:** an edit of a "You prefer…" line would put "you"
  meaning the user into the files the model reads.

## Consequences

- The conversion is a rule over words, not a parse: "the user" and "the user's" become "you",
  "your" or "yours", the verb after a subject agrees ("prefers" to "prefer"), and a "you" that
  meant Atlas in a line naming the user becomes "Atlas". Quoted words, code, links and HTML
  comments stay as written. "They" and "their" become "you" and "your" only later in a sentence
  whose subject is the user, before anyone else is named (a name, a word for a person, a plural);
  elsewhere whom they mean can't be told from the words, so they stay. A verb joined by "and"
  before a preposition is read as a noun ("emails and calls before noon") unless a preposition's
  phrase came before the "and" and the word before it isn't a plural ("beside your Gmail and work
  on"). The Rolodex's source notes and History are shown the same way (2026-11-03, issue 30).
- A forgotten line's "don't relearn" topic leaves out "user", which every stored line holds
  (`atlas.forgotten_topics`).
- Your voice is described in its own words ("Opens with 'Hi'") and is shown as written.
