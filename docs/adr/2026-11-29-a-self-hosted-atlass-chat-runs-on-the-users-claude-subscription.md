# A self-hosted Atlas's chat runs on the user's Claude subscription

Status: accepted (2026-11-29, ESO-608, phases 1 to 3 of `.scratch/claude-subscription/spec.md`).

Someone trying a Self-hosted Atlas should not need an API key: most already pay for a Claude Pro or
Max plan. Chosen in Settings › Model (or with `model: claude-subscription` in the profile's
`config.yaml`), each turn of every run, the user's chat first among them, runs on that plan through Anthropic's Claude Agent SDK (`claude-agent-sdk`), which starts the
user's own `claude` program on their own login (`atlas/harness/claude_turns.py`). Anthropic's help
article 15036540, read on 2026-11-29, says the Agent SDK and `claude -p` "still draw from your
subscription limits" when signed in with a Claude plan; the changes it announced for 2026 are
paused. The developer decided on 2026-11-29 to ship it.

## Decision

- **Claude runs the turn; Atlas decides every action.** Claude is offered Atlas's tools alone, as
  one in-process MCP server: none of Claude Code's own tools (`tools=[]`), none of the user's
  settings, connectors or MCP servers (`setting_sources=[]`, `strict_mcp_config`), and a
  permission check that refuses any tool not `mcp__atlas__*`. Every call goes through the one tool
  path (`tool_step.run_tool`), so the action decision, its cards, Auto Review and the floor decide
  it exactly as on a key.
- **Atlas's history stays the record.** Each Claude session is fresh and is told the chat so far
  from Atlas's record in its first message. Each step is saved as an assistant message with its
  call, under Claude's own tool-use id (from the PreToolUse hook), before the call runs, then the
  call's result; usage is kept at no cost. The chat page, the Trail, cards and Traces read it
  unchanged, and switching back to a key loses nothing.
- **A call that ends or holds the turn ends Claude's session there**: a question, a card, a park, a
  Stop. A message the user sends while Claude works is taken in once the step going finishes, and
  a fresh session reads it.
- **Atlas never reads, copies or imitates the login.** Nothing of the session is kept on disk
  (`--no-session-persistence`). Amended 2026-12-07: Atlas asks Claude Code who it is signed in
  as (`claude auth status --json`) and shows the email and plan it prints, and an account for
  Atlas alone is Claude Code's own sign-in in a folder of the profile's that only Claude Code
  opens (`docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md`).
- **Claude Code gets none of the engine's keys.** The SDK starts `claude` with the engine's whole
  environment and `options.env` over it, and can't remove a variable, so every variable is set
  empty there but what `claude` needs to find the user's login and run: `PATH`, `HOME`, `USER`,
  `LOGNAME`, `SHELL`, `TMPDIR`, `TERM`, `LANG`, `LC_*`, `XDG_*`, `CLAUDE_CONFIG_DIR` and
  `CLAUDE_CODE_OAUTH_TOKEN` (the token `claude setup-token` gives, for 02), and on a Windows PC
  Windows's own folders (`paths.WINDOWS_OWN`: without `USERPROFILE` Claude Code can't find the
  user's home and stops before its first word, seen 2026-12-03). The models' keys, the
  apps' sign-in secrets and the Vault's key reach it empty, and `ANTHROPIC_API_KEY` and
  `ANTHROPIC_AUTH_TOKEN` are always empty, so a stray key can't turn the plan into API billing
  (`claude_subscription.environment`; the rule every program the engine starts keeps,
  `tests/test_child_processes.py`).
- **The profile holds the choice, made in Settings › Model** (phase 2; phase 4 names which
  subscription the row is, Claude or ChatGPT,
  `docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md`). It
  is one row of the
  profile's database beside the Own model key (`store.model_keys.choose_subscription`), which
  `claude_subscription.chosen` reads at each run and each call, Auto Review's included, so
  choosing or leaving it needs no restart. config.yaml's
  `model: claude-subscription` stays as the way in without the app; Settings shows it chosen then,
  with no Stop using, since it can't undo a line in that file.
- **Choosing it checks Claude Code first, by what a turn says.** The smallest real turn on the
  user's own Claude Code (no tools, a one-word answer, the smallest model) is read for its
  sign-in: `authentication_failed` means signed out, or a pasted token refused (its init still
  reports `apiKeySource: none`, seen 2026-11-29), and an `apiKeySource` of an API key's sign-in
  means an API account, not a plan. Each failure says in plain words what to do: install Claude
  Code, run `claude` once to sign in, or on a server paste a token from `claude setup-token`.
- **A pasted `claude setup-token` token is kept like the Own model key**: sealed with the Vault's
  key, counted by the Vault as something its key must open, handed to every Claude Code start (a
  run's turn and a call beside it alike) as `CLAUDE_CODE_OAUTH_TOKEN` and never answered back.
  Saving a key switches Atlas back to it; a key saved before the subscription was chosen stays,
  for the work the subscription doesn't run.
- **Every kind of run takes its turn there** (phase 3): a Wake-up, the Round, a routine's run, the
  Coordinator, a brief, a Comeback, a Compose press and a Subagent, each with its own tools and
  prompt as on a key, so what keeps a background run's card off the chat, the Coordinator's role
  and a Subagent's narrower tools are the same code (`loop.on_claude`). A Rerun's replay and a
  Subagent type on a model of its own (the video types on Gemini, which watch videos) keep the
  loop. Each kind's endings hold: the history is compressed before a session as before a call, a
  press's answer drops its tag line, a Subagent's sign-in hands over, and once a quantum's steps
  are spent Claude's session ends at its `max_turns` and the run makes the loop's own closing
  call: a checkpoint, a Check-in, or a Subagent's report at its limit (`loop.wrap_up`).
- **A call beside a run is one Claude turn with no tools** (phase 3, `claude_once`): a chat's
  title, a compression summary, the side model's answers, memory upkeep, Auto Review. JSON comes
  through Claude Code's structured output; Auto Review's answer tool is asked for the same way and
  returned as its call, and a review Claude can't answer still becomes a card. Each call starts
  `claude`: measured on a real plan on 2026-11-29 with the SDK's `query` and the same options,
  0.2 s to Claude Code's first message and 2.6 to 4.9 s in all over ten calls (text and JSON,
  default and low effort, Opus and Haiku alike), so a call starts its own process rather than
  share a running one, and no model or effort is named: the user's Claude Code default answers.
- **What still needs an API key:** a look at a picture (the Looker), a coding job's model relay
  (it speaks the Responses wire to OpenCode on the cloud computer), and a Rerun's replay. With no
  key each says so in plain words (`claude_subscription.NEEDS_A_KEY`).

## Considered Options

- **The subscription as a key-less provider of `model_key.save`** (the phase 2 ticket's sketch).
  A provider names its models and the page its keys are made on, and a key-less save would make
  the key optional for the providers that need one. Two methods of their own
  (`model_key.use_subscription`, `.leave_subscription`) keep both shapes whole.
- **config.yaml as the one place.** The token can't go there unsealed, so it would live in the
  database anyway, and saving a key couldn't switch the chats back in the same transaction that
  keeps the key.

- **Atlas's own loop, Claude proposing one step at a time.** Worked as well and as fast in the
  prototype, but results go back as text, one SDK call per step, and Claude's own session would
  duplicate Atlas's history.
- **Reusing the Claude login ourselves** (a proxy, or Hermes's impersonation of Claude Code):
  against Anthropic's terms and the developer's decision.
- **One Claude session per chat across turns.** Faster on long chats, but two histories to keep
  in step and a restart that loses Claude's. A later, measured change.

## Consequences

- **Anthropic's terms may move again**: they changed twice in 2026. This ADR records the article's
  words and date.
- **The `claude` program must be on the engine's own machine**: true for a Self-hosted Atlas,
  never for Esoteria's hosted profiles, which keep their keys.
- **Only the user's own Claude Code runs a turn.** The runner looks for `claude` on the engine's
  PATH, then where Claude Code's installers put it (`~/.local/bin`, `~/.claude/local`,
  `~/.npm-global/bin`, `/opt/homebrew/bin`, `/usr/local/bin`), and names it to the SDK. When it
  finds none the turn doesn't start and the user reads that they install Claude Code and sign in
  by running `claude` once; it never falls back to the copy the SDK bundles.
- **The Agent SDK is an optional extra** (`claude`, installed by `uv sync --extra claude`, and in
  the dev group for tests and CI). Its wheel carries that bundled copy, about 384 MB Atlas never
  runs, so the server's install (`uv sync --frozen --no-dev`) and any other install without the
  extra leave it out. The runner imports it only when a turn starts on the subscription; without
  it the user reads the `uv sync --extra claude` to run.
- **Corrections, the request budget and Task notes don't reach a Claude session mid-turn**; they
  apply from the next session. Compaction runs before each session, and a session's steps are
  capped at what its quantum has left, where the loop's closing call takes over.
- **Calls beside a run on the subscription aren't in Atlas's Traces**, as a run's turn there
  isn't: the transport's Trace is of the Responses API call it sends.
