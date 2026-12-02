# A Rolodex page leads with a short overview

Status: accepted (2026-11-07). Amends `docs/adr/2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`.
When an overview is written is superseded by `2026-11-17-atlas-writes-a-pages-overview-ahead.md`:
it is written soon after the page changes and for every page at start, not when the page is
opened.

A Rolodex page opens on its **overview**, under "At a glance": who they are (one or two
sentences), where things stand (two or three points, each marked whose move it is: the user's,
theirs, or nobody's) and the next step. The whole page sits under it as folded rows, one per
section, each showing a short preview and opening to that section's own words exactly as the page
has them. Nothing in a row is rewritten or shortened; only the overview and the previews are new
words. A page written as prose, from before pages had sections, is split where a paragraph opens
with a bold label, with the paragraph kept whole. Prose before any heading becomes "About them",
and the Uncertainties line becomes a row of its own. A heading the page repeats (two "**You
said**" notes) is one row holding each part in page order, so no two rows share a preview
(2026-11-26).

The overview lives in the page's top block as `overview`, so the page stays one file and its
History shows each overview written. The page store checks it with the rest of the top block on
every write, whoever writes it, and refuses one over its limits, naming the limit: `who` at most
40 words, at most three `standing` points of at most 25 words each, `next` at most 20 words, each
preview at most 12 words. The lower bound is in the writing prompt and `RULES.md` instead: four
to five lines, enough to tell the user who they are, where things stand and what's next, never
the whole story. A thin page (one or two touches) says less.

Code writes the overview, not the reading. When the app opens a page that has none, or whose
words changed since its overview was written, one small structured call on the side model reads
the whole page and writes it; a page with no words below its top block is never sent. The call
is task `rolodex` in usage. Its answer goes through the page's guarded write onto the page as it
is when the answer lands, and only while its words are still the ones the call read, so it never
overwrites newer words and a change meanwhile to the top block or Touches stays. The app hears
rolodex.changed when it lands. The overview carries a fingerprint of the words it
was written from (`of`), and a page whose words no longer match shows no overview until a fresh
one is written. A stale summary is never shown beside newer words. The same words of a page
are asked about once per engine process, whether or not the call worked. An answer over the
limits is asked again once, naming each limit it broke; a preview still over its limit then is
left out, and an answer whose other lines are still over is dropped, never saved (amended
2026-11-26). Existing pages get their overview the first time they are opened; there
is no mass backfill.

Why: on 2026-11-07 the user opened Akash's page and found one long story of labelled paragraphs,
with the state of things buried in it. They approved a design that leads with a few lines and
folds the rest, and asked that "inside each dropdown" be "the actual section, word for word,
never a summary". Their first ask was for very short lines; they then asked for "at least four to
five lines" so it really tells them about the person. Muse keeps a page per person in fixed
sections ("Facts, History, The relationship, In common, Open threads as checkboxes",
`~/code/atlas-studies/competitors/findings/muse/blueprint/MAP-memory.md:134`). Atlas keeps its
free sections and folds them.

The briefing asked for a write without an overview to be refused, the way the Uncertainties line
is. That rule is not taken. The reading model can't compute the fingerprint, so it would have to
make a second model call on every write, and every page written today (and 71 page texts in the
tests) would be refused. Hiding a stale overview and writing a fresh one on open gives the same
promise: an overview the user sees always matches the words below it.

Amended 2026-11-16: the answer was written against the version the call read, while a page was
asked about once per fingerprint of its words. A Touches refresh during the call moved the
version but not the words, so the write was refused and the page never got its overview in that
process. An empty page had the model write an overview of nothing.

Amended 2026-11-26 (ESO-529): an answer over the limits was dropped whole, and the page's words
weren't asked about again until the engine restarted. In 3 of 4 live runs on DeepSeek a page
opened with no At a glance because one line ran two or three words over (a standing point at 27
of 25 words, a preview at 14 of 12). The answer is now asked for once more, with the first answer
and each limit it broke. The second answer is kept, else the first, with a preview still over
left out, as a section with no preview already folds without one; only a who, standing or next
over in both (or over in the first, with the second call failed) drops the answer. The cost is one
more side call, made only after a miss.

Amended 2026-11-26 (ESO-544): the overview and previews often only repeated the page's heading.
On a page whose words were just a title and a company, At a glance read "Acme." or "Marcus Lee
is Head of Procurement at Globex.", and the folded row read "His role and company: Head of
Procurement at Globex." (none of the 17 lines on the 9 thin sample pages said more than the
heading, live on DeepSeek, or else said what the page lacks). Fuller
pages had previews naming what a section holds ("Your note on her email and timing preference")
instead of what it says. The call is now given the heading the app shows above the overview
(name, title, company) and told to say what it and the section headings don't: a preview gives
the section's facts. A page that says nothing beyond its heading gets an answer that says nothing
(no who, standing, next or sections), and the app shows no overview, so its one row shows open, as
a page without an overview already does. That answer is saved on the page, with
the fingerprint of the words it read, so the next engine start doesn't ask again (it did: nine
more calls a start on the seeded Rolodex) and a change to the words does. History leaves that
save out: it said "Wrote the page's overview", with an Undo, on a page showing none. An answer
with other lines and no who is a miss, asked again like a limit broken, and so is one that says
nothing only once its previews over their limit are left out.
