# The prompt version is a fingerprint, and each sentence of the prompts is written once

Status: accepted (2026-11-06); built by `.scratch/prompt-sections/`.

The version stored with each session (`sessions.prompt_version`, compared by
`frozen_prompt.frozen` to decide whether a stored prompt is built again) is no longer a label
someone bumps. It is `prompt_fingerprint.fingerprint()`: sixteen hex digits of a SHA-256 over two
things. The first is the syntax tree (`ast.dump`, docstrings dropped) of every module in
`prompt_fingerprint.SOURCES`: the builders, their words, the tools modules that give them text or
toolsets, and the run kinds. The second is every registered tool's declared schema and action
words. `prompt.prompt_version()` still joins it with the token trials switched on. So any change
to the words, to a condition that picks them, or to a pinned tool's declaration rebuilds a
stored session at its next run. Layout, comments and docstrings don't.

`tests/harness/test_prompt_fingerprint.py` walks every source's imports, following re-exports to
the module that defines a name. Each module a source takes a name from must be a source, or be
listed as one that only hands the builders state (memory, the Rolodex, the skill list, the
profile's connections, config.yaml, the store), with why. State reaches a frozen prompt as it is
when the prompt is frozen, and later through the Task note, as before.

Every sentence the prompts say is written once (`tests/harness/test_prompt_sentences_once.py`,
over the same sources). A sentence two modules say is one constant in
`atlas/harness/prompt_sentences.py`, a leaf that every prompt module may import.

Why: of the 99 commits to `prompt.py` from 2026-10-20 to 2026-11-06, 49 changed nothing but the
version line. Nothing made a text change bump it, so new words could ship and leave every stored
session on its old prompt. And 77 sentences were copied between modules, where copies drift.

## Considered options

- **Hash built sample prompts.** Rejected. Every builder reads memory, the Rolodex index, the
  skill catalog and config.yaml as it runs, so the version would change on every memory save and
  rebuild every session. A condition the sample never reached would also go unseen.
- **Hash only the section texts, plus a builder revision constant for logic changes.** Rejected,
  because that keeps a hand bump for every change to a condition. The syntax tree covers both.
- **Hash the source files as bytes.** Rejected. A reformat or a reworded comment would rebuild
  every session.
- **Keep a dated label beside the hash.** Rejected. It would have to be kept by hand again, and
  `atlas cost` reads only the trials after the "+".

## Consequences

- The first deploy with this, and any deploy that changes a source or a tool's declaration,
  rebuilds every session at its next run, as a version bump did. A refactor that changes a
  source's syntax but not its output (moving a sentence into `prompt_sentences`) rebuilds too.
  That costs one uncached first call per session.
- A change outside the sources that needs every session rebuilt can edit `prompt_fingerprint.py`,
  which is a source. One known case: how a rebuild re-pins a kind's tools is the registry's
  (`kind_tools`), which is not a source. A change to that alone takes effect at the next rebuild
  another change brings.
- A new Python version can change `ast.dump`'s output, which rebuilds every session once.
- Bundled skills' catalog lines are state, like the skill list. A skill change doesn't rebuild
  sessions.
