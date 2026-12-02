# The Rolodex is an LLM wiki of markdown pages the model writes

Until now Atlas kept two stores of people and companies. Code filled the Rolodex's tables from
mail, calendar and CRM. The LLM wiki's tables, filled from Mac documents, sat beside them, and
each read matched the two by email or name. Atlas had to look in both and reconcile them, and
the user saw only half.

The two become one Rolodex, kept the way Karpathy's LLM Wiki keeps knowledge
(https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f). It is a folder of markdown
files with an index and a log, one page per person or company. The model writes, edits and
deletes the pages directly as touch points arrive, and lint keeps them honest. The page itself is
the truth, not a view built from rows. Everything about someone is on their page: who they are,
deals, who owes what, campaigns, every touch, and direct links to the people they met or are
named with. The desktop's Rolodex shows those pages.

This supersedes `2026-10-10-the-llm-wiki-is-people-and-companies-beside-the-rolodex.md` (two
stores, rows not files) and `2026-10-12-the-app-never-shows-the-llm-wiki-skills-or-projects.md`
for the wiki. It also replaces the store design in `2026-10-10-atlas-keeps-its-own-rolodex.md`,
though the decision to run no open-source CRM and to change the user's CRM only on request stands
(amended by `2026-11-09-a-write-up-updates-the-deal-in-the-crm.md`: a meeting's write-up also
updates the deal the call was about, unless the user switched that off).
It also supersedes `2026-10-19-atlas-may-save-useful-evidence-while-working.md`: runs no longer
save evidence as they go (knowledge_save is retired); the nightly reading reads the day's work.

## Considered Options

- **One view over two stores.** Rejected: two places for one fact keeps the confusion.
- **One database of sourced rows, rendered as markdown.** It keeps per-line sources, code-checked
  quotes and merge Undo. Rejected for model-written pages that read like a person's file and that
  the model can restructure freely.

## Consequences

Old Atlas's failures with model-edited files (a second write wiping a page, one person under two
names, a stale index) and its two-way CRM bridge come back as risks the new design must answer.
Features that read rows today must read the pages instead: the Rolodex tabs, worth, Left out,
CRM links, routines and commitments due.

The model also does the reading. It fetches mail, calendar, CRM, documents and messages with its
own connector tools: everything it can in the first week, then each night since its last reading,
and for one person before it uses their page. Code collects nothing. It keeps only guardrails: the
spending caps, a check of each page's top block, one handle on one page, no stale writes, one git
commit per change, and an index rebuilt from the files. Spec: `.scratch/rolodex-wiki/spec.md`.
