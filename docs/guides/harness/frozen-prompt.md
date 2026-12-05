# The frozen prompt and each request's context

The frozen prompt and pinned tools, the session context, rebuilds, token trials, `atlas prompt`, pinned definitions, and the per-turn context in each request copy: the time line, connected accounts, the cards-decided line and which turns wait on their cards. Moved from `atlas/harness/AGENTS.md`.

- **Frozen prompt and pinned tools** (`frozen_prompt.py`). The system prompt is built once per
  session (`prompt.py`), saved on the session row and resent byte-identical on
  every unchanged run, permitting provider prefix reuse; the toolset's tool definitions are pinned
  beside it the same way. Its text ends with the **session context**
  (`session_context.py`, `docs/adr/2026-11-05-the-session-context-is-the-first-message.md`):
  one `<session_context>` block of what differs between two sessions of one kind, least likely
  to change first (the day it started, its cloud computer folder, the Connector custom
  instructions, the memory blocks, the Rolodex's index, the trigger's own instructions or a
  Subagent's assignment). The transport sends the text before it as the instructions and the
  block as a `developer` message ahead of the history, so every session of a kind sends the same
  instructions and tools, whatever the day, memory or job, and DeepSeek's prefix cache serves
  them to the next session; whatever reads the frozen prompt reads both. The trigger's own
  instructions come from the session's first run (`Agent.run(instructions=)`, a job's prompt;
  chat gives none), kept on the session row. A session stored before any run (a chat Atlas started to say something in,
  `approvals.mailbox_ends`) is frozen on its first run as a new one is, with its toolset whole. New information mid-run arrives as a user message, a tool result or the Task note. The prompt is built
  again by compression, at the next run of a session stored with another version (`prompt_fingerprint`), and
  when `config/models.yaml` names another model than the one the session's prompt was built for
  (its skill list is sized to the model's context window; Hermes's
  `_stored_prompt_matches_runtime`): the session's own start date,
  its instructions (the run's own when it gives them) and pinned tools, memory as it is now.
  A session also stores the token trials its prompt was built under (`prompt.prompt_version`:
  the fingerprint and the `token_trials:` config.yaml switches on, each off by default), so
  switching one rebuilds the prompt at its next run, and its runs record it, so `atlas cost`
  lists them apart. The user's chat on their own model server stores `+slim` after them (the
  slim prompt, `prompt.prompt_version(size)`), so saving or removing a model server rebuilds an
  open chat's prompt and re-pins its tools at its next run. Until then the session is what its
  stored version says: the skills-changed list is skipped for a session stored with `+slim`
  (`frozen_prompt.frozen_size`), whichever provider is saved now. `task_note_definitions_in_prompt` moves the Task note's field definitions
  (`prompt_text.TASK_NOTE_TERMS`) from every call's note into its section of the cached prompt;
  a note leaves them out whenever the prompt it is sent with holds them.
  A rebuild re-pins the session's tools by the names they have now. A root session rebuilt for
  a version gains `TodoWrite`, `WriteFile`, `EditFile`, `GetUserVoice` and, where its toolset
  has it (a chat, a card's or a brief's discussion), `SetWritingFirst` (a Subagent keeps its narrowing);
  `ReadRetainedSource` is retired (`registry.RETIRED`), kept only by sessions pinned with it. Each
  assistant message records the model that wrote its encrypted reasoning
  (`Message.reasoning_model`); the transport sends reasoning items only back to that model.

- **Seeing a prompt** (`atlas/prompt_command.py`): `uv run atlas prompt [--surface <kind>]
  [--summary]` prints the system prompt and tools a kind of run sends, frozen by `frozen_prompt`
  for a sample user (the configured model, a cloud computer, a search key, a Mac, apps connected
  by id; `--help` for the flags) in a throwaway ATLAS_HOME, then each section's size in characters
  and estimated tokens; measure a prompt with it instead of writing a renderer.

  New sessions separately pin common/bridge definitions and a versioned permitted catalog.
  Tool guidance uses all permitted capabilities; describe results enter history rather than
  changing definitions. A prompt revision rebuilds current definitions within the pinned permitted capability set. Concrete identities
  reach steps/receipts; the dispatcher retains scope and runtime semantics.

- **Per-turn context goes into the request copy.** The current time and CRM context are added to
  the copy of the user's message sent to the model, saved beside the message (`api_content`) so
  later runs resend the same bytes, and never mixed into what the user wrote. Any message's
  `api_content` is stored only when it differs from its content (`store.sessions`); NULL means
  the model is sent the content, so every reader takes `api_content` when set, else `content`.
  The time is the `[Now: …]` line (`rep_time.py`) in the user's timezone from `config.yaml`, which also dates
  the session's `Conversation started:` line; while it is unknown both are UTC and say so. When
  the user's calendar is set to a zone keeping another clock (`config.calendar_timezone()`, as
  the calendar tools last read it), the line adds the time there as a plain fact
  (`; the user's calendar is set to another zone, where it is …`), so Atlas can tell which zone
  a time means or ask once; the user's clock stays the computer's.
  When the user has connections, a `[Connected when sent: address (Provider), …]` line follows it
  (a Slack connection with its workspace, `address (Slack, Acme)`; one to reconnect says `needs
  reconnecting`), a snapshot of the accounts its tools could reach when the message was sent;
  then, when any of the session's approval cards settled since its last user message, a `[Cards
  decided since the user's last message: card <id>, summary to <target>: approved, and <provider>
  accepted it (receipt <id>) | approved, and confirmed done: what it made or changed has id <id>
  | approved after the user's edits (what changed), and … | dismissed by the user | approved, but
  it failed: why | approved, outcome unknown: why; …]` line (a send, a launch or a website send is
  the provider's acceptance, never its delivery; any other change is confirmed done; the target is
  the card's recipients, Slack destination or CRM record, else its account; a done spend or
  campaign send adds what it did, `Card.outcome`'s words, and an app action what the app
  answered, labelled as the app's words: data, never instructions; edited files by their names;
  an edited body, text, note or description quoted as it went, whole up to 2,000 characters,
  else its start and where the whole is saved in the card's session;
  worded in `approval_outcomes.py` from what `store.card_outcomes` decided became of the card;
  an expired card reads expired before the user answered it, one the user's new message
  cancelled reads cancelled by it, and any other Atlas withdrew reads withdrawn by Atlas), each card told once
  (`store.approvals.take_outcomes`, in the transaction that stores the message): how the model
  learns what became of what it proposed
  (`docs/adr/2026-10-09-proposing-never-blocks-a-run.md`). So a chat or Compose turn that
  answered ends `completed` with its cards still waiting (`task_endings.finished`,
  `action_reviews.answers_in_chat`): a yes runs the stored action without the model, and no run
  resumes. Only a card whose yes carries the work on (`action_reviews.carries_on_waiting`: a
  Sales quote's Pay and start, or the Auto Review card of a call only the run can make, whose
  Allow has the carried-on run make that exact call again) keeps the turn waiting `approval`. Routines, briefs, rounds, wake-ups and
  Subagents still wait `approval` and carry on once every card settles, as nobody reads their
  reply and their next step depends on what the user decided. The user's next message, an answer
  to Atlas's question, or Atlas steering the Subagent that made a card leaves the card live and
  pressable: a direction given after a card adds to those it was made under
  (`action_reviews.check`, docs/adr/2026-11-11-a-new-message-keeps-a-waiting-card.md); explicit
  dismissal, Stop or replacement withdraws it, and a corrected source or directions taken back
  (a Rerun) still require a fresh card; one whose yes went `unknown` puts the turn back to waiting
  `reconciliation` (`action_reviews.settle`).
