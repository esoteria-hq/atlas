# A guide holds rules and a map

Status: accepted (2026-11-14).

The area guides (`AGENTS.md`) had grown into manuals: the desktop guide was 48,985 words, the API
guide 41,321, and the tools guide's one "Tools" section 3,290 lines. An agent couldn't hold one in a
read, and every change added to it. Now each guide is capped at 10,000 words and holds two things:
the rules that need judgment before touching anything in its area, and a **guide's map**, one line
per topic naming the **topic file** under `docs/guides/<area>/` that holds that topic's detail. A
topic file is capped at 10,000 words too. After the split the six guides are 1,600 to 2,700 words
each (`wc -w`).

Two checks hold it. `scripts/check_changes.py` fails a change that takes a guide or a topic file
past the cap or grows one already past it, its message saying where the words go instead; it counts
words, so rewrapping lines makes no room. `scripts/check_docs.py` fails a topic file no guide's map
names, and a pointer outside `.scratch/` to a topic file that doesn't exist, saying to point it at
the topic's new file or at its guide's map.

The order is Dune's: code first, then static checks, then verification, and prose last, because
rules, skills and `AGENTS.md` "need judgment and can be skipped or forgotten"
(`~/code/atlas-studies/grokbot/DUNE.md`, line 33). A rule a check can hold becomes that check and
one line citing it; what a module does is its first line; only a rule that needs judgment stays as
words (`CODING_STANDARDS.md`, Definition of done, item 4).

## Consequences

- Each guide was sorted paragraph by paragraph so nothing was lost: a table per guide under
  `.scratch/dune-lockdown/<area>-guide/` records each paragraph's kind, where it went and the
  evidence, and a rule the guide calls checked was proved by breaking it.
- Once merged, the topic files are the source. A topic past its cap splits into files of their own,
  each named in its guide's map; a closed note under `.scratch/` may keep pointing at the old name.
- A line in a guide is a rule or a map entry. Detail added to a guide belongs in its topic file.

## Considered options

- **Cap guides in lines (800, as code files are).** Rejected: joining wrapped lines made room
  without moving a word, so the cap counts words.
- **Move the detail into code comments.** Rejected: the modules are near their own 800-line cap.
