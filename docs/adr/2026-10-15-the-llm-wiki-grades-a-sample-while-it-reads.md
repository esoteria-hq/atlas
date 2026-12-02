# The LLM wiki grades a sample while it reads

To know how far its pages can be trusted, the wiki needs each fact checked against the document
it came from. The wiki keeps no document text, and the documents stay on the rep's Mac, so a
check run later would have to fetch every file again over the Mac line, and the Mac might be
asleep. So the check happens while the reading still holds the words. One file in
`llm_wiki.check_one_in` (10) that the reading reads with AI on each Mac gets one more model call.
That call grades each line the file wrote against the document's words around its quote, as
supported or not, with a short why. Only the grade is kept.

The score is worked out when it is read, from those grades and what has become of each line
since:

- **Made up:** never supported.
- **Out of date:** supported, but no document stands behind it any more, or another document
  calls it earlier.
- **Correct:** everything else.

`atlas llm-wiki accuracy` prints it from the profile's database, without the engine or the Mac.

Trade-offs:

- The check costs about one call in ten more, counted toward the wiki's spending limit, so a
  first fill spends a little more of its $25.
- A fact is graded once, on the version read then. It never becomes "made up" afterwards; it
  can only go out of date.
- A fact is matched to a newer version of its file by its words, so a newer version that says
  the same thing in other words counts it out of date.
- The grader is the same model that read the document, so a mistake both calls share goes
  unseen. The quote check keeps that to how a quote is read.

Pattern from OpenWiki's LEDGER eval (`langchain-ai/openwiki`, `evals/ledger/`), whose verdicts are
supported, stale and invented. Only the idea is used.

Superseded by `2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`: lint grades a sample of claims against their source notes.
