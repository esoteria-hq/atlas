# evals/: does Atlas behave well?

One folder per question, each with a `README.md` (the question and how to run it), fixtures, a
scorer, and committed `results/`. Score from what the run did (tool calls, the final draft), and
run against a weaker model as well as the production one: strong models hide prompt and schema
problems.

- `compose-finds-thread/`: does a Compose press read the email open on screen?
- `compose-reads-connection/`: does a press over a connected app's page (a HubSpot deal, the
  Stripe dashboard) read the figure through that connection, not off the picture? Paid runs
  pending.
- `draft-quality/`: is what Compose writes only the text Tab would type?
- `task-routing/`: does chat prefer adequate memory, APIs and retrieval; delegate generally;
  and use the computer only when needed? Paid runs are explicitly pending.
- `compression-summaries/`: does a compression summary keep ids, emails, amounts, the user's
  exact words and open to-dos? Six made-up long sessions; paid runs pending.
- `code_handover/`: does a coding program carry on work another began, when the user switches? A real
  Claude Code on five jobs, against the newest message alone.
- `chat-titles/`: does a chat's first message name it? Every question or request, however casual,
  must; only a bare greeting, thanks or a test waits for the next message.
- `chat-next-steps/`: does a chat reply offer the useful next step, ask to connect the app that
  holds the answer, start the work on a yes, and stay quiet when nothing follows?
- `tools-and-memory/`: equal-capability disclosure comparison and immediate preference
  saving/recall, with hard evaluator-owned call/spend bounds and explicit execution status.
- `connector_guides/`: model-directed guide selection and workflow adherence, comparing the
  previous Skills paragraph with stronger complex-workflow guidance on synthetic MCP/API data.
- `skill_picking/`: does a chat load the skill a request needs before it starts the work, with
  the chat's real prompt and the real catalog, in a quiet and a busy (over-budget list) setup?
- `user-stories/`: 96 natural user turns in 16 story arcs, run against the
  engine with their synthetic source files and scored by the chat's SendToUser rules and each
  case's tool checks; a reader judges the expected evidence. Paid runs are the developer's call.
- `lessons/`: does the weekly Lessons review learn only what the user's actions show? Eight
  labelled Cards logs (never-seen cards, the narrowest scope, a Preference, handled elsewhere, a
  buyer, a lapse) through the review's own call and code's checks, on the live model.
- `rolodex-score/`: how good is the Rolodex and past-chat search, and is a change to either
  better or worse? Made-up users' mail fills the Rolodex through the real reading on DeepSeek,
  and four of them also hold past chats; each question is scored on the right answer, the
  evidence opened (an email thread or a past chat), the page read and the cost, and
  `compare.py` sets a change's score beside the score before it.
- `noise/`: does Atlas bring the user what matters and only that? The real Decision model on 42
  labelled changes, and end-to-end live runs scored by what reaches Needs you. `atlas trace
  misses` turns a user's misses into more cases to scrub and add (its README, Misses into cases).
- `needs-you/`: does the order of Needs you let the user reach what has a deadline, and does Atlas
  suggest an answer to its own question only when what it found points to one? The first runs the app's
  own list over made-up busy days with no model; the second runs real models on 18 labelled questions.
- `automationbench/`: does Atlas finish Zapier's AutomationBench business workflows (all six
  business domains and simple tasks on Gmail, Calendar, Sheets, Drive, HubSpot, Salesforce, Slack),
  scored by each task's own checks of what changed in its simulated company? The worlds, frozen
  splits and run history live in the atlas-bench repo.
- `scorecard/`: unified Phase 1 raw-metrics ledger, 4-pillar Atlas Phase-1 Index, rubric spec, and
  Meta-Harness promotion comparator across `automationbench`, `rolodex-score`, `noise`,
  `skill_picking`, `compression-summaries`, `lessons`, `task-routing`, and `user-stories`.
- `code_advisor_fusion/`: does cross-family `CodeAdvisor` Fusion Pairing improve Atlas Code pass
  rate and cost efficiency over single-model runs across 8 git-repo engineering tasks with hidden
  `pytest` verifiers? Supports offline `--dry-run` and live `--mode compare` runs.

Both drive Atlas's own app (`engine.py`: a throwaway profile, the tests' fake Google holding
`mailbox.py`'s mail, a real OpenAI model) and score with `scoring.py`, whose scorers and engine
are tested on the fake OpenAI in `tests/evals/`. Run them from the repo root with `PYTHONPATH=.`
and `OPENAI_API_KEY` set; they are never part of `scripts/check`. `--token-trial <name>`
(repeatable) switches a token trial on in every case's profile and names the results file for it,
so a run with it compares with one without (`docs/guides/harness/frozen-prompt.md`, token trials).
