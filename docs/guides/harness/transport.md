# The transport and model calls

One history format and three transports (the Responses API's, the Messages API's for a user's own Anthropic or OpenRouter key, and generateContent's for their Gemini key; their own model server takes the Responses API's), the model APIs, reasoning, cache scopes, notes, structured output, model errors and their deadlines, a model nobody can call, and usage and pricing. Moved from `atlas/harness/AGENTS.md`.

- **One history format, two transports.** History is stored as `atlas.store.sessions.Message`;
  `openai_transport.py` converts it to Responses API input at the edge (reasoning items before
  the assistant text they came with), sends each tool with any `anyOf`/`oneOf`/`allOf` at the top
  of its parameters moved into its description (`function_tools.sendable`: OpenAI refuses the
  whole request otherwise; the stored schema keeps it for catalog checks), streams with
  `store: false`, and sends `reasoning.effort`
  explicitly from `config/models.yaml` (why Responses only:
  `docs/adr/2026-10-09-openai-responses-api-only.md`). The model's API (`model_apis.py`,
  models.yaml `llm.apis`; `docs/adr/2026-10-24-models-run-on-any-responses-api.md`) is OpenAI's,
  Kimi's or DeepSeek's, whose differences that module holds: Kimi takes only `low`, `high` and `max`
  efforts, isn't asked for encrypted reasoning or summaries, returns its reasoning as summary
  text, streamed as `ReasoningThought` and stored and resent whole, and takes no
  `tool_choice: "none"`, so a call that may call no tool goes to it without tools. DeepSeek's
  takes `none` (no thinking), `low`, `high` and `max`, isn't asked for encrypted reasoning or
  summaries, and streams its reasoning as `reasoning_text`, yielded as `ReasoningThought` and
  stored and resent whole; it ignores `prompt_cache_key`, caching by prefix itself. It refuses a
  function call sent back without its own reasoning before it, so calls another model made go
  with a placeholder thought (`reasoning_with_calls`); each profile sends it an anonymous `user`
  id (`user_ids`); its price is halved off-peak, so a call is billed at the response's
  `created_at` (`pricing.PeakHours`). Any API's 402 is the out-of-credit ModelError, never
  retried; `atlas model-balance` reads DeepSeek's account (`balance_path`). A run's OpenAI calls
  also send `reasoning.summary` from models.yaml `llm.reasoning_summary` (Hermes's
  `summary: "auto"`) and stream each finished summary part as `ReasoningThought`; encrypted
  reasoning items are stored without their summaries, so they are never resent. A call OpenAI refuses summaries for (an organization
  it hasn't verified) goes again without them, and no later call of the process asks for them. Every `ModelRequest` names its
  `cache_scope`, sent as `prompt_cache_key` `<profile>:<cache_scope>`: a run's calls use the
  session id, a side call its kind (`title`, `vision`, `rolodex`, `memory_upkeep`, …), so
  one user's many tasks don't crowd one cache route. A request's `note` goes after the history:
  plain application guidance as a `developer` message, or a typed `ContextNote` with evidence
  preceding trusted guidance. Neither is stored. Callers size `answer_tokens` for the
  answer only: the transport adds the reasoning headroom to every call.

- **A user's own model key.** Every `OpenAITransport` built with the profile's database asks
  `own_model.OwnModel` on each call whose key it goes out on (`store.model_keys.use`;
  docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md). On the user's OpenAI key
  it is the same Responses transport with their client and model, and so on their DeepSeek or
  Kimi key, with that Model API's differences (the provider row's `api`); on their Anthropic or
  OpenRouter key, `messages_transport.py`, which takes the Responses body this transport writes
  (`responses_body`) and says it again as a Messages API request: instructions as the cached
  system prompt, developer notes as the user's turn, each turn's tool results first, tools as
  `input_schema`, structured output as `output_config.format`, the effort as
  `output_config.effort`. On an Anthropic key its SendToUser asks for `eager_input_streaming`:
  Anthropic otherwise holds a reply's words back until all are written. It no longer checks that
  call's input, so one that isn't whole JSON goes to the tool as written and is refused, one left
  open, or in a reply that didn't stop to call it, is a retried ModelError, and either takes back
  the words already shown; a 400 naming the field sends the call again without it. OpenRouter is
  never sent the field. It streams back the same parts; a thinking block is stored as the
  reasoning item it came as and resent unchanged, to the same model only. Its errors follow the
  rules below by status, an error event sent mid-stream after a 200 (`overloaded_error`,
  `api_error`, `rate_limit_error`) by the status its type stands for, so a busy provider is
  tried again; a reply stopped at `max_tokens` or `model_context_window_exceeded` is
  `OutputLimitReached`. A call on the user's key is priced at nothing (`own_model.NOTHING`). The
  provider refusing the key (401 or 403) keeps it refused until a new one is saved, and the user
  is told in plain words by status (refused, out of credit); on the own-key Plan a missing,
  refused or unopenable key is `YourKeyNeeded` (a `ModelNotSetUp`, reason `your_key`) and never
  falls back to Atlas's key, while on Atlas's Plan Atlas's key stands in. A call going out on the
  user's key never reads the Model allowance's line: it costs Esoteria nothing.
  On their Gemini key it is `generate_content_transport.py`, which says the same Responses body
  again as a `streamGenerateContent` request, its key in `x-goog-api-key`: instructions as the
  system instruction, developer notes as the user's turn, function results first in theirs,
  tools as `functionDeclarations` with `parametersJsonSchema`, structured output as
  `responseJsonSchema`, the effort as `thinkingLevel` (low, medium or high) and thought
  summaries asked with `includeThoughts`. Gemini signs the first function call of a reply, or
  with none its words, with a thought signature it must get back on it: each is stored as a
  `thought_signature` reasoning item naming its call and resent on it, to the same model only;
  the first call of a turn another model made goes with Google's `skip_thought_signature_validator`.
  Google refuses a key with a 400 `API_KEY_INVALID`, read as refused like a 401. Its free tier's
  429 names the quota: a minute's is retryable after the `RetryInfo` delay, and a day's is
  `UsedUpUntil` midnight Pacific time, which a run waits out as `plan-limit`, a chat's too. Every quota with no `quotaValue` is a model the free
  tier doesn't include: `ModelNotSetUp`, waiting on the user to choose another. Its 503 for a
  model too busy carries the row's `busy_tries` (`ModelError.busy_tries`), since Google counts
  each 503 against the day: `ModelError.most_tries` gives a run's call two tries
  (`task_progress.defer`'s `most`) and a title, a compression summary or a closing call one.
  On the user's own model server (Ollama, LM Studio, llama.cpp's llama-server or vLLM) it is the
  Responses transport again, at the address its check kept (`model_providers.ServerModel`,
  checked by `harness.model_server`), with `model_apis.SERVER`'s differences: reasoning resent as
  the words it came as, OpenAI's three efforts, `no-key` as the key when the user gave none. Its
  budget is the window the server runs the model with. A model the check found calls no tools is
  sent none (Ollama refuses a call with tools to it), so its words end the run and are sent; one
  that takes no pictures gets a note in place of each picture the user sent, and a look at a page
  (`vision.py`) fails at once with `own_model.CANT_SEE` (`CantSee`), nothing sent. The server's
  "exceeds the available context size" is an overflow. A call it fails otherwise is said of the
  user's server (`own_model._SERVER_SAYS`): not reached (retried), too slow to begin, a refused
  request, a problem on its side (retried)
  (docs/adr/2026-12-03-a-user-can-run-atlas-on-their-own-model-server.md).

- **A profile on the user's Claude subscription** (chosen in Settings › Language, kept in the
  profile by `store.model_keys.choose_subscription`, or `model: claude-subscription` in its
  `config.yaml`; `claude_subscription.chosen(database)` reads both, at each run and each call;
  docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md). Every
  run's turn, whatever its kind, takes `claude_subscription.turns` at `loop.run_turns` in place of
  `_turns` (`loop.on_subscription`: all but a Rerun's replay and a Subagent type on a model of its own),
  keeping `spoken` and the agent's task events. Before each session the history is compressed when
  due (`loop.compress_due`); once the quantum's steps are spent (Claude's `max_turns`), the run
  makes the loop's closing call (`loop.wrap_up`). It starts `claude_turns` only when the Agent SDK (the
  engine's optional `claude` extra, imported there alone) and the user's own `claude` are
  installed (`users_claude`: the PATH, else where Claude Code's installers put it; never the
  SDK's bundled copy), else the turn ends on plain words (`NO_AGENT_SDK`, `NOT_INSTALLED`).
  A token from `claude setup-token` pasted in Settings reaches the child as
  `CLAUDE_CODE_OAUTH_TOKEN`, and an account for Atlas alone as `CLAUDE_CONFIG_DIR` and
  `CLAUDE_SECURESTORAGE_CONFIG_DIR` (the folder a Mac's Keychain entry is named for) both set to
  `paths.plan_sign_in_dir` (`claude_subscription.signed_in_with`); signed out there, a turn or a
  call says to sign in again from Settings (`subscription_choice.failure`), and with that folder
  gone nothing starts Claude Code or Codex at all (`subscription_choice.atlas_folder_gone`), since
  either would make it afresh. Choosing it runs
  `claude_subscription.check` first: the smallest real turn on the user's Claude Code
  (`claude_sign_in.signed_in`: no tools, one word, `haiku`), read for `authentication_failed`
  (signed out, or a token refused; the init's `apiKeySource` is `none` either way) and for an
  API key's sign-in in `apiKeySource` (`/login managed key`), never Claude Code's login itself.
  `claude` starts with every variable of the engine's environment emptied but what it needs to
  find the login and run (`claude_subscription.environment`). Each session's instructions are `responses_body`'s, written to a file
  (on the command line they pass Linux's longest argument); its first message is that body's
  input as text (`claude_history`). Atlas's tools are one in-process MCP server; Claude Code's own
  tools, the user's settings and MCP servers stay off, and any other tool is refused. Each call's
  id comes from the PreToolUse hook; its step is saved with the call before `run_tool` runs it,
  and Claude reads the result as the model would (`source_evidence.tool_result`). A run that speaks
  asks for the session's raw stream events (`include_partial_messages`) and for tool input as Claude
  writes it (`CLAUDE_CODE_ENABLE_FINE_GRAINED_TOOL_STREAMING`), from which
  `claude_sends.SendStreams` shows a SendToUser's words as Claude writes them; words whose call
  never comes (a message Claude Code began again, a Stop, a correction, a limit) are taken back. A
  "Start a new chat" chat the user writes in asks for the same events, and
  `claude_answers.AnswerStream` shows its plain text from them, settled by each block once it comes
  whole; a Stop or a correction keeps the part on screen, as on a key. Usage is
  recorded per Claude call at no cost. A call beside a run goes to Claude at the top of
  `OpenAITransport.stream` (`claude_subscription.serves`, `claude_once`): one session with no tools,
  JSON through Claude Code's structured output (`output_format`), a single answer tool (Auto
  Review's) as that tool's call; Auto Review's reviewer, made at start with or without a key,
  goes there from the next review once the subscription is chosen. A look at a
  picture, or a call offering tools to call, goes on to the key, and with none says it needs one
  (`subscription_choice.needs_a_key`). Tests play Claude with `tests/fakes/fake_claude.py`
  (`claude_turns.use_client`), its turns and its calls beside a run.

- **The user's ChatGPT subscription** (Settings › Language, the same row with its name `chatgpt`, or
  `model: chatgpt-subscription`; `subscription_choice.chosen` reads which, config.yaml first, at
  each run and call; docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md).
  Every run kind's turn takes `codex_subscription.turns` at `loop.run_turns` (`on_subscription`:
  not a Rerun's, nor a Subagent type's on a model of its own), compressing before each thread and
  ending at the quantum's step cap with `loop.wrap_up`, as on Claude. It runs `codex_turns` when
  the user's own `codex` is found (`users_codex`: the PATH, else where its installers put it),
  else the turn ends on `NOT_INSTALLED`. Each thread starts the user's Codex as `codex app-server`
  (`codex_program.opened`: Codex's own tools off, `SWITCHED_OFF`; Atlas's pinned model entry,
  `MODEL_ENTRY`, whose model config.yaml's `chatgpt_model:` can change; an allow-list of the
  engine's environment, never an OpenAI key) in an empty folder under the profile
  (`paths.codex_dir`), and asks `account/read`: anything but a ChatGPT sign-in ends the turn in
  plain words. JSON-RPC over its stdio is `codex_app_server.Connection`. Atlas's tools go in as
  dynamic tools on `thread/start` (read-only, `approvalPolicy: never`, ephemeral, the run's
  instructions as `baseInstructions`); the first message is `claude_history.first_message` with
  Codex's own opening. Each `item/tool/call` is saved as a step with its call and run through
  `run_tool`, its result answered back; approvals Codex asks for are declined and other requests
  refused; a tool item of Codex's own starting ends the turn (`OWN_TOOL`); a call that ends or
  holds the turn sends `turn/interrupt` and ends the program. Usage comes from
  `thread/tokenUsage/updated` per model call, at no cost. Settings' check
  (`codex_subscription.check`) is the same start and `account/read` with no thread. A call beside
  a run goes to Codex at the top of `OpenAITransport.stream` when the plan can make it
  (`codex_subscription.serves`, `subscription_choice.plan_answers`, the rule Claude's calls keep):
  one turn on a fresh thread with no tools (`codex_once`), JSON and a single answer tool (Auto
  Review's) through the turn's `outputSchema`, made strict on the way in as OpenAI requires and its
  nulls for left-out properties taken out of the answer. Each call starts a fresh Codex, about 1.1 s
  of a title's 4.7 s (measured 2026-11-29). Tests play Codex with `tests/fakes/fake_codex.py`
  (`codex_app_server.use_server`), its runs' turns and its calls beside them.

- **Every model call's usage is recorded.** The transport splits OpenAI's usage once (uncached,
  cached and cache-write input add up to everything sent; output includes reasoning) and prices
  it from `pricing.PRICES`, keyed by model: a model with no price stops the engine at start, and
  a request over the model's long-context threshold is billed whole at the higher step. Whoever
  makes the call records it with `atlas.store.usage.record_usage(..., task=..., call_id=reply.call_id)` (`run`, `title`,
  `compression_summary`, `task_checkpoint`, `memory_upkeep`, `GetUserVoice`, `vision`, `request_scope`
  (since the safety check went, the custom MCP effect reader `mcp_effects`),
  `rolodex` (side calls outside a run: offer replies, page suggestions, write-up parts), and the
  short readings `routine_reading`, `app_act_reading` and `draft_revising` (`side_calls.ask`, at
  the `reading` effort), and `auto_review` (Auto Review, `docs/guides/harness/auto-review.md`); `llm_wiki` stays in `usage.Task` for the
  retired LLM wiki's rows. Side calls and the short readings record a null session; a Rolodex
  reading is a run, recorded as `run` under its task. Run calls also name their
  stored assistant reply (`message_id`).
  `MessageComplete.usage` totals the run's calls.

- **Structured output.** A `ModelRequest(output=OutputSchema(name, schema))` is sent as the
  Responses API's `text.format` `{type: "json_schema", name, schema, strict: true}`, so the
  reply's text is JSON that fits it; no `output`, no `text` is sent. Strict mode asks every
  property be required (a nullable one typed `["string", "null"]`) and every object
  `additionalProperties: false`. The caller parses the text (the side calls outside the harness,
  through `atlas.strict_json`: offer replies, page suggestions, write-up parts). The fake OpenAI scripts it as a JSON object part and answers 400
  `scripted_reply_off_schema` for one that doesn't fit, as OpenAI never would. A failed call's
  `ModelError.status` is OpenAI's HTTP status (None when it never answered or isn't set up), so a
  caller can tell a call worth trying later from one the request itself made fail. Its message is
  what the user reads when a run fails, so it says what happened in plain words by status ("Atlas's
  model is busy right now", "Atlas's reply was cut off before it finished") and never names the
  model's company or quotes it (`ModelNotSetUp.cause`, below, names the server's missing or
  refused key for Esoteria alone); OpenAI's own words stay in the call's Trace (`traces.ended`).
  Nothing branches on the message: callers read `status` and `retryable`, and `retry_after`,
  the wait a refusing API asked for (`retry-after-ms`, `retry-after`), which a task's next try
  honours. Every call keeps to config.yaml `execution:` limits, the same on every API: the client
  connects within `model_connect_seconds`. The transport's watch (`model_call_limits.watched`)
  fails a call whose model hasn't begun answering (its first reasoning or words) within
  `model_first_token_seconds` (150) of sending, a deadline nothing heard moves: DeepSeek keeps a
  request queued for the model alive with `: keep-alive` lines for up to 10 minutes, and a chat
  sat on one for 5 (live 2026-11-07).
  After the model begins, it times only real silence, any event or keep-alive line putting it
  back, and fails a call silent for `model_idle_seconds` (90). A model on the user's own server
  takes `model_server_first_token_seconds` (1800) and `model_server_idle_seconds` (300) instead:
  without a graphics card it reads Atlas's first request for many minutes. Both
  fail as retryable ("Atlas's model took too long to answer"), traced `stalled:first-token` or
  `stalled:idle`. While a reasoning item is open on an API that
  keeps its thinking to itself (OpenAI: summaries come now and then, or never once refused) a
  model thinking is quiet, so that silence may last `model_thinking_seconds` (`stalled:thinking`);
  DeepSeek and Kimi stream their thinking, so their silence there is a stall. Each read of the
  call waits out the longest silence the watch allows, as a backstop. A stream that ends before its reply did is retryable too (`ended-early`). A
  reply stopped at its output limit (`incomplete:max_output_tokens`) raises `OutputLimitReached`,
  never tried later unchanged: the run asks again at once, once, with
  `conversation_notes.OUTPUT_LIMIT_NOTE` after the history (large content in parts), and a second
  in a row ends the turn "Atlas's reply was cut off before it finished." Any other `incomplete`
  reason ends it so at once. Words a given-up call streamed (asked again at once, or tried later
  as the task yields) are taken back with a `MessageRetract` of exactly those words, before the
  call that replaces them, so no client keeps them on screen.

- **A model nobody can call holds the work.** `ModelNotSetUp` (the API's key missing, a 401 for
  the server's key, a 402 out of credit) is the server's problem, not the run's: the loop holds
  the task (`model_holds.hold`, wait `model`, held: no stuck card or notice of its own), the
  problem is kept once, in the user's plain words for the desktop's health line (`model.health`,
  which reports the problem only once raised: at once when a run the user started met it,
  `run_kind.Run.users_words`; else once a model call fails a minute or more after it was first
  met, in practice the held task's retry; it stays raised until the model works, and a cleared
  problem starts again unraised) and beside them its `cause` in the server's words (the API and its key or account), which the
  builder reads as root and tells Esoteria's Accounts Slack once as it starts and once when it's
  over (`atlas.builder`, docs/adr/2026-11-04-the-builder-tells-slack-when-the-model-cant-be-called.md);
  the run's wire still ends `error` in the user's plain words, with `held` true
  (`MessageCompletePayload.held`, never on a Compose press), so a chat says "Atlas will answer
  this once its model is back." rather than that the reply failed, and the reply comes later as a
  normal `message.complete`. Each upkeep pass the held task waiting longest tries again once a
  minute (`model_holds.try_again`), each try a run of its own; the first model call a run makes
  that works, a checkpoint's or Check-in's included, lets every held task go on
  (`model_holds.works`). A task held while its run was still going, which ended only after such a
  call cleared the problem, goes on at the next pass (`try_again` with no problem kept). Each run
  that ended held keeps the Run outcome `waiting` only until its task's next run begins
  (`runs.begin`), so after an outage `atlas trace list` reads no run "still waiting" once its
  work went on; the run's Langfuse tags, sent once as it ended, keep `waiting`. The deploy's smoke check refuses a release whose model has no key
  (`atlas model-ready`, docs/adr/2026-10-25-a-model-nobody-can-call-holds-the-work.md).
  An invited guest whose Free week's Model allowance the builder found used up
  (`config.model_allowance_used_up`) is held the same way before any call is sent
  (`AllowanceUsedUp`, a `ModelNotSetUp` with the cause `model_holds.ALLOWANCE_USED_UP`, reason
  `allowance_used`; the model relay refuses a coding job's call with 402): its health line reads
  `allowance_used` and offers Start a plan, a held chat reply says a plan carries it on, and the
  builder lifts it once they pay or the allowance is raised
  (`docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md`). On the own-key
  Plan, a key missing, refused or that won't open holds the run the same way (`YourKeyNeeded`,
  reason `your_key`): the health line's `fix` is `yours`, and a held chat reply says to add the
  key in Settings › Language. So does a call with no key at all where no gateway names a Plan and the
  key file has none (a self-hosted Atlas, `responses_errors.no_key`): its words say to add a key
  or choose a Claude or ChatGPT subscription there, and the held chat reply names the same
  choices when `model_key.get` has no plan and no working key or subscription (`needs-key` or
  `key-refused`). A subscription the user chose that can't run (its program missing, not signed
  in, or the engine's `claude` extra missing) is theirs to fix too: a run's turn ends `error`
  with reason `your_key`, and a call beside a run raises `YourKeyNeeded`, so it holds the same
  way; its words name the subscription and what fixes it ("Atlas can't use your Claude
  subscription: Claude Code isn't signed in. …, or choose another in Settings › Language."). The
  desktop decides each line by one rule over `model_key.get` (`shared/no-ai.ts`, `heldOn`): the
  choices with nothing chosen, the engine's words on a subscription, the key on a plan; the chat's
  ending line (`app/session/HeldOnYourKey.tsx`), the health line and a Compose press's notice
  each carry a button that opens Settings › Language.

- **A failed run says why.** A model error ends a run `error` with its reason
  (`ModelError.failure`, the one place; the wire's `MessageCompletePayload.reason`):
  `model_off` (`ModelNotSetUp`), `allowance_used` (`AllowanceUsedUp`), `your_key`
  (`YourKeyNeeded`), `model_busy` (429, 503, 529), `too_slow` (408, 504, a stall,
  `ModelTooSlow`), else `other`; an ending `error` with none says `other`. A Compose press, or a
  helper of one (`Run.in_compose`), never waits; its failed turn ends and says why: a
  retryable error ends it at once instead of trying later, and a model nobody can call is noted
  for the health line (`model_holds.noted`, kept a minute though nothing is held, so the pill's
  Open Atlas finds it) without holding its task. Its pill says each reason
  (`desktop/src/main/compose/press-phase.ts` `FAILED`). Chat and background work keep holding
  and trying again.

- **The user's plan at its usage limit holds its work until it resets.** A run's turn on the
  user's Claude or ChatGPT subscription that meets the plan's usage limit (Claude Code's
  `rate_limit`, Codex's `usageLimitExceeded` or `rateLimitExceeded`) ends as a busy model's call
  does in work nobody is waiting on (a routine's run, a Wake-up, the Round's, a Subagent, the
  Coordinator, a turn of Atlas's own in a chat such as a Comeback): it yields, nothing it did lost or done again, and its task waits `plan-limit`
  (`plan_limit.waits`, `task_progress.wait_for_plan`) until the reset the plan named (Claude
  Code's `rate_limit_event` `resetsAt`, Codex's used-up window in `account/rateLimits/updated`),
  up to a minute past it, or, when it named none, a minute doubling to ten; it never pauses as
  stuck, and the run's line reads "Waiting for your plan's usage limit to reset". The user's own
  chat turn or Compose press ends `error` (`model_busy`) saying the plan is at its limit, as
  before. Claude Code's own words at the limit are never kept as the run's reply. A call beside a
  run at the limit fails retryable (`claude_once`, `codex_once`), so Auto Review fails safe into
  its card and a title is tried again later.
