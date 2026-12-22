# A self-hosted Atlas's chat runs on the user's ChatGPT subscription

Status: accepted (2026-11-29, ESO-608, phase 4 of `.scratch/claude-subscription/spec.md`).

Amended by `2026-12-22-a-chatgpt-plan-makes-its-own-pictures.md`, which also quotes what OpenAI now
says of an app driving the user's own Codex.

The ChatGPT half of
`docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md`, under the
same rule: the model runs the turn; Atlas decides every action. Many people trying a Self-hosted
Atlas pay for ChatGPT rather than Claude. With Settings › Model › Use my ChatGPT subscription, or
`model: chatgpt-subscription` in the profile's `config.yaml`, Atlas's runs and model calls go to
their ChatGPT plan through their own Codex, signed in with `codex login`. No API key.

OpenAI's pages, read on 2026-11-29: the app-server docs (learn.chatgpt.com/docs/app-server) say
"Codex app-server is the interface Codex uses to power rich clients (for example, the Codex VS
Code extension). Use it when you want a deep integration inside your own product"; the help
article "Using Codex with your ChatGPT plan" (11369540) says "Codex is included across ChatGPT
plans, including Free and Go" and "Model usage counts toward your normal Codex usage limits". No
page found allows or forbids a third-party app driving the user's own Codex; the Terms of Use
forbid sharing account credentials, which Atlas never touches.

## Decision

- **The user's own `codex app-server`, over stdio.** JSON-RPC, one message a line, pure Python
  (`harness/codex_app_server.py`); no new dependency. Atlas finds `codex` on the engine's PATH,
  then where its installers put it, and never bundles one.
- **Atlas's tools alone, every call through `run_tool`.** They go in as dynamic tools on
  `thread/start`; Codex asks Atlas to run each one (`item/tool/call`) and waits for the answer, so
  the action decision, its cards, Auto Review and the floor decide it exactly as on a key
  (`harness/codex_turns.py`). A call to a tool that isn't Atlas's is answered refused.
- **Codex's own tools are off, and anything of its own is refused.** Nineteen of its features
  are switched off (`codex_program.SWITCHED_OFF`: the shell, code mode, apps, plugins, Subagents,
  search, the browser, hooks, memories and the rest), with web search, skills, memories, notify,
  personality, developer instructions and its notes on the folder off; the thread is read-only,
  asks nothing (`approvalPolicy: never`), keeps nothing (`ephemeral`) and works in an empty folder
  under the profile. Amended 2026-12-09: Codex deep-merges TOML tables (`mcp_servers`, `plugins`,
  `apps`) across config layers, so `-c mcp_servers={}` leaves `[mcp_servers.*]` entries from
  `~/.codex/config.toml` (such as ChatGPT.app's `node_repl`) enabled and spawned on every thread;
  `codex_program.start_thread` therefore asks Codex's `config/read` for its effective config and
  switches every configured MCP server, plugin and app off (`enabled: false`) in `thread/start`'s
  `config`. Every approval Codex asks for is declined; any other request is refused; an item of a
  tool of Codex's own starting anyway ends the turn in plain words.
- **Atlas pins the model's entry.** Codex's own entry for its default model offers dynamic tools
  only through code mode, a program Codex runs, which Atlas never starts: with code mode off the
  model got no tools at all (seen 2026-11-29). So Atlas hands Codex one model entry
  (`codex_program.MODEL_ENTRY`, Codex 0.172.0's for `gpt-6.2-sol`, with tools as plain functions
  and no shell, search or experimental tools), whose model `chatgpt_model:` in config.yaml can
  change. On the real sign-in the model listed only Atlas's tools and Codex's
  `request_user_input`, which it called Plan mode only; called, it would reach Atlas as a
  request, which Atlas refuses.
- **Codex's version is checked, not trusted.** The switches were proven on Codex 0.172.0
  (`codex_program.KNOWN_GOOD`). A new version can add a tool none of them switch off, so the
  version Codex reports at the check is kept with the choice and Settings names it plainly when
  it differs; each turn logs it.
- **The sign-in is what Codex says of it.** Settings' check starts Codex and asks `account/read`:
  a ChatGPT account (with its plan) passes, an API key or a cloud account doesn't, nobody means
  run `codex login`. No turn is spent. Each chat turn asks again before its thread starts, so an
  API-key sign-in never bills an account. Atlas never reads `~/.codex/auth.json`.
- **Codex gets an allow-list of the engine's environment**: what it needs to find its sign-in and
  run (`PATH`, `HOME`, `CODEX_HOME`, `LANG`, `LC_*`, `XDG_*` and a few more, and on a Windows PC
  Windows's own folders, `paths.WINDOWS_OWN`) and a company proxy or certificate. `OPENAI_API_KEY`, `CODEX_API_KEY` and every key of the engine's never reach it.
- **Same record, same turn shape as Claude's.** A fresh thread each turn, told the chat so far
  from Atlas's record in its first message; each step saved with its call before the call runs;
  a call that ends or holds the turn interrupts Codex's turn (`turn/interrupt`) and ends the
  program; a Stop ends it at once; usage recorded per model call at no cost.
- **One subscription at a time.** The profile's one subscription row says which
  (`model_subscription.name`, claude or chatgpt), so choosing one leaves the other; saving a key
  or Stop using goes back to the key. Codex signs in only on its own (`codex login`, its device
  code on a server), so ChatGPT has no pasted token.

## Considered Options

- **Codex's own default model.** Tried first: its entry is code-mode-only, so Atlas's tools never
  reached the model. Code mode on would mean Codex running code of its own.
- **`codex exec` with Atlas's tools over MCP.** Worked in the prototype, but each call would
  reach Atlas through an MCP server running as a program of its own, and Atlas would have no way
  to answer Codex's requests or interrupt its turn when a call holds it.
- **A second table beside Claude's.** Two rows could both be set; one row with its name can't.

## Consequences

- **OpenAI may change Codex or its terms.** This ADR records the pages' words and date; a new
  Codex version is named in Settings until it is proven and `KNOWN_GOOD` moves.
- **Every run and side call runs on ChatGPT, as on Claude** (phase 3's rule, with
  `loop.on_subscription` and `subscription_choice.plan_answers` shared by both): every run kind's
  turn, and titles, summaries, Auto Review, the side model and memory upkeep as one Codex turn with
  no tools (`codex_once`). OpenAI's structured output takes only a strict schema, so a call's
  schema is made strict on the way in and the nulls standing for left-out properties are taken out
  of the answer. A look at a picture, a coding job's model relay and a Rerun's replay still need a
  key, in the same words as on Claude.
- **A fresh Codex per call costs about a second.** Starting the app-server and reading its account
  took 1.1 to 1.2 s of a title's 4.1 to 4.7 s and of an Auto Review's 6.7 s on the real ChatGPT
  Pro sign-in (2026-11-29), against 0.2 s for Claude Code. Keeping one app-server alive between
  calls would save it; not done yet.
- **Corrections and compaction between steps don't reach a Codex turn mid-turn**; they apply from
  the next turn, as on Claude.
