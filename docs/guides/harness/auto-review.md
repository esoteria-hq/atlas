# The action decision and Auto Review

What the harness gives the action decision, and Auto Review's side call: its prompt, its input, the verdict, its time limit, model and traces. Moved from `atlas/harness/AGENTS.md`.

- **The action decision is the tools', not the harness's**
  (`docs/adr/2026-11-05-one-action-decision-answers-two-questions.md`). Whether a call runs, waits
  on a card, is refused or asks is answered by `tools.action_decision` (`decide_call` before it
  runs, `decide_card` when its card is made), which dispatch asks; the harness decides none of
  it. It gives each run's `ToolContext` the three things the decision needs from outside the
  tools: the reviewer (`auto_review`, `auto_review_runs.RunReviews`, a port), the card desk
  (`card_desk`, `Agent(card_desk=)`, the API's `DeskCards`: it applies the card a call proposed
  and settles the step) and the hook that prepares a held call's card (`prepare_review`, the
  API's `action_review.prepare`; None in a run the API didn't start, such as a Rerun). The run a
  decision reads is the context's `run` (`store.run_kind.Run`, built from the task), never the
  task's trigger, toolset or parent read again.

- **Auto Review** (`auto_review.py`, `docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`): `auto_review.check(reviewer, action, excerpt, rules, *,
  invoked_skills=(), firing_routine=None) -> Verdict | ReviewFailed` is one side call with the
  reviewer prompt (`auto_review_prompt.txt`; the firing
  routine carries no provenance, as every routine save is reviewed when made; edit it only to
  swap a name, and keep it whole through `text_security.redact`, which the transport runs
  on every instruction) and the answer tool (`auto_review_answer.py`). Its one input message is
  labelled sections each holding JSON (`<` escaped, so no quoted text closes a section): trusted
  user instructions (`auto_review_excerpt.excerpt_of(messages)`: the user's last 2 messages and
  last 2 question-card answers, never a tool result, a `from_atlas` message, a summary or the
  model text sent in place of the user's words; the firing routine's saved instruction, which only
  the engine names), Atlas's last 4 messages as untrusted narration and, for a call working the
  cloud computer, entries labelled `computer`: every earlier `browser_*`/`computer_*` input and
  text output since the user's request, the newest 10, each cut at 4,000 characters
  (`auto_review_excerpt.computer_steps`, the call under review left out), the whole excerpt cut
  to a budget of 32,000 characters, oldest first, Atlas's messages
  before computer steps, question answers and the user's words (`within_budget`), the proposed
  call (tool, description, arguments, Atlas's effect class, account; for an app or MCP call its
  `tool_definition` is the app's own tool, its server, name, description and MCP annotations,
  beside the Atlas tool it is `called_through`; for a cloud computer command,
  `command`: the command, folder, `isolated_box`, and for a skill helper its script; and for
  `UpdateRoutine` create/update
  `write_provenance`: `user` when the user's own words started the work,
  the call's run, `run_kind.Run.users_words`, else `untrusted`), the user's rules as
  `project_permissions.auto_run` allow and block instructions (`RuleSentences`: Allow
  automatically, Ask first) and invoked skills. The verdict is normalised: a BLOCK
  naming no effect, a trusted destination or nobody who sees it is an ALLOW; an answer applying
  one of the user's Ask first rules is a BLOCK whatever it decided (Ask first wins, in code), its
  reason the user's card's ("Your Ask first rule “…” asks you first.") and the rule kept as
  `paused_by_rule`, as on a BLOCK the reviewer made by that rule; a
  proposed allow rule comes only with a BLOCK not made by an Ask first rule, and names the saved
  Allow rule it rewords (`proposed_allow_rule_replaces`) only when it keeps that rule's
  words in order and adds to them (`_only_adds_to`); applied rules are the
  `matched_allow_instruction` and `matched_block_instruction` the reviewer copied, only when they
  are the user's own sentences; and `action_description` says what a blocked call does. It gets one try of 15 seconds, then `ReviewFailed`, which
  the caller turns into a card. `ReviewFailed.failure` says what failed on the last try
  (`tool_context.ReviewFailure`): its time ran out or the model was too slow (`timed_out`), the
  model busy (`model_busy`), the user's own provider's free calls used up for the day
  (`used_up_today`, a `UsedUpUntil`), the free week's allowance used up (`allowance_used_up`), the
  model not set up or the user's key missing or refused (`model_unavailable`), any other model
  error (`model_error`), or an answer that isn't a verdict (`unreadable`); it is read from the
  error's own kind (`ModelError.failure`), never from the provider's words. It runs on models.yaml `llm.reviewer` (`config.reviewer_model()`,
  `auto_review.reviewer(openai, database)` given a client of that model's API), is recorded under
  usage task `auto_review`, and each review is an `auto_review` entry among the run's traced tool
  calls (the action; decision, reason, rules applied and the rest of the verdict, or
  `REVIEW_FAILED` with its `failure`; seconds taken; start and end), so its Langfuse copy shows it as a tool span
  beside the review's generation, under `auto_review:<review_id>`. The action decision calls it
  through the run's `ToolContext.auto_review`, `auto_review_runs.RunReviews` (the Agent's, on
  `reviewer_openai`, whose transport picks each review's route as it is made, so a choice in
  Settings › Language reaches the next review with no restart: the Claude subscription, the user's
  own key, else that client; with none of them the review fails into a card): the excerpt from the root task's session (computer
  steps from the session doing the work, a Subagent's own when it is one's), the rules as
  saved, and the firing routine from `task_authority.of` on a routine's run. What the action
  decision does with the answer: `docs/guides/tools/action-decision.md`.
