# Third-party notices

Code and documents copied into this repository from other projects, with their licenses.

## Public Suffix List parser and data

Sign-in email boundaries use the `publicsuffixlist` dependency and its bundled Public Suffix
List, including private hosting suffixes. The dependency reads its packaged list locally;
Atlas does not fetch suffix updates at runtime.

- Parser: [ko-zu/psl](https://github.com/ko-zu/psl), copyright ko-zu, Mozilla Public License 2.0.
- Data: [Public Suffix List](https://publicsuffix.org/), its community contributors,
  Mozilla Public License 2.0.
- License: [Mozilla Public License 2.0](https://mozilla.org/MPL/2.0/).

## Atlas's Docker image

The image the root `Dockerfile` builds carries Debian's packages (Chromium, tini, git and their
libraries) and the Python packages the lockfiles name, each under its own license. The image
keeps each Debian package's terms in `/usr/share/doc/<package>/copyright` and each Python
package's in its `*.dist-info` folder.

- Base images: [python](https://hub.docker.com/_/python) (`3.12-slim-trixie`, Debian 13) and
  [astral-sh/uv](https://github.com/astral-sh/uv) 0.11.2 (MIT or Apache 2.0), which only builds it.

## Microsoft's Visual C++ runtime on Windows

Atlas doesn't carry or serve Microsoft's Visual C++ runtime. On Windows, the installer
(`scripts/install-windows/code.ps1`) has the user's PC download Microsoft's Visual C++ v14
Redistributable (`vc_redist.x64.exe`) from Microsoft, at the permalink Microsoft documents
(<https://aka.ms/vc14/vc_redist.x64.exe>). It checks that it came over https and carries
Microsoft's signature, and copies `msvcp140.dll` and `msvcp140_1.dll` out of it beside the
install's Python, without running it. Each file must have a valid signature under Microsoft's
root (its own, or a Windows catalog's), name itself as that file from Microsoft Corporation, be
version 14.40 or newer, and be built for x64. The files stay Microsoft's, copyright Microsoft
Corporation, under Microsoft's license terms for the Redistributable
(<https://aka.ms/VCRedistLicense>), not under Atlas's Apache 2.0 license.

## TypeScript and React's types for the Canvas compiler

Atlas's repository doesn't carry them. On a Mac or Linux, the installer
(`scripts/install-unix/code.sh`) has the computer download three npm packages from npm's registry
(<https://registry.npmjs.org>) into the installed code's `desktop/node_modules`, at the version
and SHA-512 integrity `desktop/bun.lock` pins, for the engine's Canvas compiler; a server release
carries the same packages under `canvas/node_modules`. Each keeps its own license file in its
folder.

- [TypeScript](https://github.com/microsoft/TypeScript), copyright Microsoft Corporation, Apache
  License 2.0.
- [@types/react](https://github.com/DefinitelyTyped/DefinitelyTyped), copyright Microsoft
  Corporation, MIT License.
- [csstype](https://github.com/frenic/csstype), copyright Fredrik Nicol, MIT License.

## Playwright for Atlas's browser scripts

Atlas's repository doesn't carry it. On a Mac or Linux, the installer
(`scripts/install-unix/code.sh`) has the computer download `playwright-core` from npm's registry
(<https://registry.npmjs.org>) into the installed code's `cloud_computer/run_code/node_modules`,
at the version and SHA-512 integrity `cloud_computer/run_code/package-lock.json` pins, for the
scripts Atlas runs on its browser's page; a cloud computer gets the same package when it is
provisioned. It keeps its license and notices in its folder.

- [Playwright](https://github.com/microsoft/playwright), copyright Microsoft Corporation, Apache
  License 2.0.

## T3 Code's render counter

`desktop/tests/renders/render-counter.ts`, which counts React's commits and component renders
for the main window's render budgets, is adapted from T3 Code's `apps/web/test/renderCounter.ts`.

- Source: [pingdotgg/t3code](https://github.com/pingdotgg/t3code), copyright 2026 T3 Tools Inc.
- License: [MIT](https://github.com/pingdotgg/t3code/blob/main/LICENSE).

## eslint-plugin-react-you-might-not-need-an-effect

`desktop/lint/you-might-not-need-an-effect.mjs`, the rules the desktop's lint runs against
effects that copy or derive state, is the plugin's 1.0.2 `dist/index.mjs`, copied whole but for
its ESLint configs and their import of `globals`, so `bun lint` runs it with no ESLint package.

- Source: [nickjvandyke/eslint-plugin-react-you-might-not-need-an-effect](https://github.com/nickjvandyke/eslint-plugin-react-you-might-not-need-an-effect),
  copyright 2025 Nick van Dyke.
- License: MIT License — Copyright (c) 2025 Nick van Dyke. Permission is hereby granted, free of
  charge, to any person obtaining a copy of this software and associated documentation files (the
  "Software"), to deal in the Software without restriction, including without limitation the
  rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the
  Software, and to permit persons to whom the Software is furnished to do so, subject to the
  following conditions: The above copyright notice and this permission notice shall be included in
  all copies or substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT
  WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
  MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
  AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN
  ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR
  THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## phonenumbers (libphonenumber's metadata)

Phone numbers are put in international form (E.164) with the `phonenumbers` dependency, a Python
port of Google's libphonenumber that carries libphonenumber's numbering metadata for every region;
it reads its packaged metadata locally (`atlas/phone_numbers.py`).

## tree-sitter and tree-sitter-bash

Atlas Code's shell command safety classifier (`atlas/code_shell_policy.py` and
`desktop/src/main/code-tools/shell-policy.ts`) parses POSIX/Bash command ASTs locally using
`tree-sitter`, `web-tree-sitter`, and `tree-sitter-bash` (including its packaged WebAssembly
grammar `tree-sitter-bash.wasm`).

- [tree-sitter / web-tree-sitter](https://github.com/tree-sitter/tree-sitter), copyright Max
  Brunsfeld and contributors, MIT License.
- [tree-sitter-bash](https://github.com/tree-sitter/tree-sitter-bash), copyright Max Brunsfeld and
  contributors, MIT License.

## OpenUI Lang Core and Zod

Atlas's inline generative UI renderer (`desktop/src/renderer/components/openui/`) parses and
validates `openui` fenced blocks locally using `@openuidev/lang-core` and `zod`.

- [@openuidev/lang-core](https://github.com/thesysdev/openui), copyright Thesys Inc., MIT License.
- [zod](https://github.com/colinhacks/zod), copyright Colin McDonnell, MIT License.

- Library: [daviddrysdale/python-phonenumbers](https://github.com/daviddrysdale/python-phonenumbers),
  copyright David Drysdale and contributors, Apache License 2.0.
- Metadata: [google/libphonenumber](https://github.com/google/libphonenumber), copyright Google
  and contributors, Apache License 2.0.
- License: [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0).

## Four API connector interface metadata

The Firecrawl, Mailgun, Zoho CRM and Zoho Desk catalogs under `atlas/integrations/catalogues/`
derive endpoint descriptions and request schemas from their official public API definitions,
inspected on 2026-10-26. These are API interface
metadata, not copied vendor SDK implementations. The original Atlas guides adapt workflow
families from Firecrawl's and Mailgun's own packages; their CLI/MCP code and credential
helpers are not included or executed. No license grant for vendor services is inferred.

## Connected sales API interface metadata

`atlas/integrations/catalogues/sales/` pins API request metadata inspected on 2026-10-16 from
Clay's https://developers.clay.com/openapi.json, Instantly's
https://api.instantly.ai/openapi/api_v2.json, Pipedrive's
https://developers.pipedrive.com/docs/api/v1/openapi.yaml and openapi-v2.yaml, and HubSpot's
public https://api.hubspot.com/public/api/spec/v1/specs index and its linked API documents.
The generated files contain interface metadata, not vendor SDK implementation code.

## BlitzAPI public interface metadata

`atlas/integrations/catalogues/blitz.json` records request schemas and endpoint descriptions
from https://docs.blitz-api.ai/api-reference/v2.openapi.json, inspected on 2026-10-16. Atlas
removes examples/default annotations, requires whole result/page counts and disallows unknown
top-level inputs. This is API interface metadata; no Blitz SDK implementation was copied.

## coreyhaines31/marketingskills and anthropics/knowledge-work-plugins

The 37 business packages under `skills/` contain curated, modified Atlas procedures derived
from Marketing Skills commit `28e4a81a3464475cbccc3c2bbcfe414bcabae32b` (MIT,
Copyright (c) 2025 Corey Haines) and Anthropic Knowledge Work Plugins commit
`02ffa99ff00ce4d3046ccebabb8357cb39f3ab06` (Apache-2.0). Each package's SOURCE.json
records the exact contributing paths and revisions; applicable full licenses are retained
in its licenses directory. Atlas replaces upstream commands, installation, storage, provider
assumptions, approval rules and numerical claims with its own workflows. Only authored Atlas
references and the original Atlas cash helper ship; no upstream CLI/helper implementation was
imported.

## langfuse/langfuse

`infra/langfuse/docker-compose.yml` is adapted from Langfuse's `docker-compose.yml` at v4.63.0
(https://github.com/langfuse/langfuse): its services, images and environment, with Atlas's
changes (pinned images, telemetry and sign-up off, ports bound to the machine but the web's, the
first project and Admin made from setup's `.env`). The span attributes Atlas sends
(`atlas/proactive/trace_spans.py`) follow Langfuse's documented OpenTelemetry mapping; no
Langfuse code is copied there.

MIT License — Copyright (c) 2023-2026 ClickHouse, Inc. (the `ee/` folders, not used, are under
Langfuse's own enterprise licence)

## cloudflare/web-bot-auth

The Web Bot Auth tests (`cloud_computer/tests/test_web_bot_auth.py`,
`tests/gateway/test_key_directory.py`, `tests/test_web_bot_auth.py`) copy expected values from the
test vectors at commit `2c3eb0bb9afb648ab9b8c1440701c20cc9bdd5f0`
(https://github.com/cloudflare/web-bot-auth,
`packages/web-bot-auth/test/test_data/web_bot_auth_architecture_v1.json`): the RFC 9421 Ed25519
test key, its keyid, and one vector's nonce, Signature-Input and Signature. The signer
(`cloud_computer/cloud_computer/web_bot_auth.py`) and the key directory (`atlas/web_bot_auth.py`)
are Atlas's own, written against the drafts and Cloudflare's documentation; no code is copied.

Apache License 2.0 — Copyright (c) 2025 Cloudflare, Inc.

## anthropics/skills

`skills/frontend-design/SKILL.md` is copied from `skills/frontend-design/SKILL.md` at commit
`41bbe19d1a1a7eaab5e7bb9050a417e5c6cffc8f`, its body unchanged; Atlas widened the frontmatter
description and pointed its license line at the package's `licenses` directory, which holds the
full license. SOURCE.json records the source.

Apache License 2.0 — Copyright Anthropic, PBC

## FluidInference/FluidAudio

`desktop/native/mac/Sources/Nemotron3/` is the modified split-graph Nemotron diarization port
from old Atlas, originally FluidAudio v0.17.1, commit `5c51c5c`. Apache License 2.0;
the full license and retained attribution/modification headers are in that directory.
Upstream: https://github.com/FluidInference/FluidAudio.

The runtime speaker model is the NVIDIA Nemotron 3 Diarization checkpoint converted by
FluidInference, distributed under NVIDIA Open Model, Data and Weights License 1.1.
It is downloaded separately, not included in this repository or application. The pinned
revision and each artifact's checksum are in `desktop/src/main/meetings/diarizer.ts`.
Model source: https://huggingface.co/FluidInference/nemotron-3-diarization-coreml.

## NVIDIA speech models (Settings › Speech: Dictate, Compose, recordings and meetings)

Atlas downloads NVIDIA NeMo-Speech.cpp v0.3.1 under the Apache License 2.0. Its release archives
carry the license and notices for the bundled components.
Runtime source: https://github.com/NVIDIA/NeMo-Speech.cpp/releases/tag/v0.3.1.

Atlas downloads NVIDIA's Parakeet TDT 0.6B v3 Q8 weights under CC BY 4.0 and NVIDIA's Nemotron 3
Diarization Q8 weights under the NVIDIA Open Model, Data and Weights License 1.1. NVIDIA
published both GGUF conversions. The pins are in `atlas/speech_models.py`.
Model sources: https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3 and
https://huggingface.co/nvidia/Nemotron-3-Diarization.

The other models Settings › Speech offers are downloaded only when the user asks for one, each
pinned by its size and SHA-256 in `atlas/speech_models.py`:

- Parakeet TDT 0.6B v2 (NVIDIA, CC BY 4.0). NVIDIA publishes it only as a `.nemo` checkpoint;
  Atlas downloads the Q8 GGUF that opragmatico made for Goscriber with NeMo-Speech.cpp v0.3.0's
  converter, also CC BY 4.0: converted from `.nemo` to GGUF and its weights quantized to 8 bits,
  not retrained. It is not an NVIDIA release, and NVIDIA does not endorse it. Sources:
  https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2 and
  https://huggingface.co/opragmatico/parakeet-tdt-0.6b-v2-nemo-speech-gguf.
- Nemotron Speech Streaming English 0.6B (NVIDIA Open Model License, NVIDIA's own GGUF).
  Source: https://huggingface.co/nvidia/nemotron-speech-streaming-en-0.6b. License:
  https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/.
- Nemotron 3.5 ASR Streaming 0.6B (OpenMDW License 1.1, NVIDIA's own GGUF).
  Source: https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b. License:
  https://openmdw.ai/license/1-1/.

## President Kennedy's "ask not" (the speech key check's sample)

`atlas/voice/ask-not.wav`, which Atlas sends to a speech provider to check the user's key, is
about five seconds ("ask not what your country can do for you") cut from the `jfk.wav` test file
of NVIDIA NeMo-Speech.cpp v0.3.1 (Apache License 2.0). The recording is of John F. Kennedy's 1961
inaugural address, a work of the US government in the public domain.
Source: https://github.com/NVIDIA/NeMo-Speech.cpp/blob/v0.3.1/test_files/asr/wav/test/jfk.wav.

## NAudio

The Windows recorder depends on NAudio 2.2.1, MIT License, Copyright (c) Mark Heath.
Source and license: https://github.com/naudio/NAudio/blob/v2.2.1/license.txt.

## mattpocock/skills

`.claude/skills/` (copied from commit `b0618bc`; `code-review` renamed to `review`; ADRs named by date
instead of number; `retro` copied unchanged from commit `4ae2317`).

MIT License — Copyright (c) 2026 Matt Pocock

## cursor/plugins (pstack)

`.claude/skills/create-verification-skill/` and `.claude/skills/maintain-verification-skill/`
(copied from `pstack/skills/` at commit `e5a02f8`; their `.cursor/skills/` paths changed to
`.claude/skills/`). `.claude/skills/verify-atlas/` is what the first generated for this repo, in
the shape of its `references/feature-map-example/`.

`.claude/skills/create-formal-verification-skill/` and
`.claude/skills/maintain-formal-verification-skill/` (copied from `pstack/skills/` at commit
`ae5650f`). The first's pointer to pstack's `/statechart` was at first replaced by a plain
instruction to retell each counterexample as its shortest path, and points at `/statechart` again
now that this repo has it.

`.claude/skills/statechart/` (copied from `pstack/skills/statechart/` at commit `35a9094`). Its
`scripts/test/` is left out, with the test script and `fast-check` dev dependency in
`scripts/package.json`; its Run step takes Java and TLC from `scripts/formal.py install` through
the `JAVA` and `TLA2TOOLS` variables the command already reads, in place of mise.

`.claude/skills/correct/`, `blast-radius/`, `benchmark-checklist/`, `typescript-best-practices/`,
`unslop/`, `bro/` and `ketchup/` (copied from `pstack/skills/` at commit `99b609a`). Cursor-only
steps (its model roles, `arena`, `how`, `why`, `/visualize`, the poteto-mode playbooks) are
replaced by this repo's tools and paths; `benchmark-checklist` takes in
`principle-explain-the-number`; `typescript-best-practices` uses the generated contract types in
place of zod.

`.claude/skills/no-comments/`, `.claude/skills/principle-fix-root-causes/` and
`.claude/agents/comment-sicko.md` (copied from `pstack/skills/` and `pstack/agents/` at commit
`2f87c85`). Comment Sicko's keep list follows this repo's comment rule (any
one-line why that names its record stays, and so does a suppression in this repo's form), its
suppressions include Python's, and it runs on Opus; `/no-comments` stops on uncommitted work instead
of committing it, and its unattended runs are `full-send`'s.

`.claude/skills/full-send/` takes these rules from `pstack/skills/poteto-mode/` (commit
`6b03002`, pstack 0.15.36): the Bug fix playbook's reproduce-first and failing-repro-before-fix
steps, Babysit's handling of a failed check (one fresh run for a flake, a stale base rebased
rather than re-run), Shipping's verdict from an agent that did not write the code and its
`git patch-id` rule for a rebased patch, Autopilot-full's rule against rebasing for every move of
trunk, and the principles `principle-attack-the-premise` and
`principle-sequence-verifiable-units`.

From the same commit: `.claude/skills/swarm/` and `.claude/skills/show-me-your-work/` adapt
`pstack/skills/swarm/` and `pstack/skills/show-me-your-work/` to Claude Code (its Agent tool in
place of Cursor's cloud agents and model roles; verifiers drive `verify-atlas`;
`show-me-your-work/scripts/log.sh` and `references/decision-log-template.tsv` are copied
unchanged). `.claude/skills/full-send/list.md` follows the Autopilot-full, Autopilot-stack and
Orchestrate playbooks of `pstack/skills/poteto-mode/`: one owner per item, a verdict only from
agents that did not write the code, fresh agents for fix rounds, and an hourly audit.
`.claude/skills/create-verification-skill/` takes that commit's three added rules (launch from an
empty data dir, never weaken a journey to pass, list what a stand-in did that the target won't).

From the same commit: `.claude/skills/poteto-mode/` adapts `pstack/skills/poteto-mode/` (its
Non-negotiables, Principles index, Autonomy and Subagents sections, and the Bug fix, Feature,
Refactoring, Perf issue, Prototype, Investigation, Multi-phase plan, Session pickup and Pause
safely playbooks) to Claude Code and this repo: proof runs through `verify-atlas` and
`scripts/check`, its PR, Babysit, Shipping, Autopilot and Orchestrate playbooks give way to
`full-send` and `full-stop`, and its model roles and Cursor tools are dropped. From
`pstack/skills/poteto-mode/` at commit `c742dd6` it also adapts the Writing the reply and Comments
sections, the Bug fix playbook's hand-off of the investigation and the fix to subagents, and the
Hillclimb, Runtime forensics, Trace forensics, Autonomous run, Authoring a skill and Worktree
cleanup playbooks (Atlas's capture tools, Claude Code's `loop` and Monitor in place of Cursor's
`/loop`, `writing-for-agents` in place of `create-skill`, and every removal approved by the
developer path by path). `scripts/worktree-audit.sh` adapts `scripts/worktree-audit.sh` from that
commit to Claude Code's session folders, locked worktrees and branches behind their remote.
`.claude/skills/how/`, `why/`, `architect/`, `interrogate/`, `teach/` and `recall/` adapt the
skills of those names (Cursor's Task tool and model roles replaced by Claude Code's Agent tool;
`why`'s evidence sources replaced by this repo's git history, ADRs, specs, tickets and reference
studies; `architect` takes in the parts of `pstack/skills/arena/` it used). Their `references/`
files, `.claude/skills/in-your-own-words/`, `sharpen/`, and the `principle-*` skills
(`attack-the-premise`, `boundary-discipline`, `build-the-lever`, `experience-first`,
`foundational-thinking`, `laziness-protocol`, `minimize-reader-load`, `never-block-on-the-human`,
`outcome-oriented-execution`, `prove-it-works`, `redesign-from-first-principles`,
`sequence-verifiable-units`, `subtract-before-you-add`, `type-system-discipline`) are copied with
links to principles this repo keeps elsewhere pointed at the checks `scripts/check changed` runs or the `correct`
skill, and a line of Atlas context in a few. Poteto-mode's one-line entries for
`exhaust-the-design-space`, `guard-the-context-window` and `migrate-callers-then-delete-legacy-apis`
keep what this repo had of those three skills.

Synced from `pstack/skills/` at commit `aa9d1df`: added `.claude/skills/reframe/`, `no-prose/`,
`figure-it-out/`, `reflect/`, `automate-me/`, `technical-writing/`, `ketchup-video/`, and the nine
remaining `principle-*` skills (`encode-lessons-in-structure`, `exhaust-the-design-space`,
`explain-the-number`, `guard-the-context-window`, `make-operations-idempotent`,
`migrate-callers-then-delete-legacy-apis`, `model-the-domain`,
`separate-before-serializing-shared-state`, `test-behavior-not-implementation`); added
`.claude/skills/poteto-mode/playbooks/eval.md` and `visual-parity.md`; updated
`.claude/skills/statechart/` (including `scripts/lean/`, `janitor.ts`, `kill.ts`, Windows line-ending
handling, and `references/render.md`, keeping `scripts/test/` omitted and `scripts/formal.py` for
Java and TLC); and updated `architect/`, `how/`, `why/`, `sharpen/`, `unslop/`,
`benchmark-checklist/`, `teach/`, `poteto-mode/`, and the nine updated `principle-*` skills while
preserving Atlas paths, `disable-model-invocation: true`, and `verify-atlas` rules.

MIT License — Copyright (c) 2026 Lauren Tan

## t3dotgg/tstack

`.claude/skills/full-send/scripts/pr-wait` is `skills/babysit-pr/scripts/pr-wait` (commit
`1085050`), changed so a draft PR is never green and the green decision is a function a test
can feed. `.claude/skills/full-send/SKILL.md` follows `skills/full-send/SKILL.md` and
`skills/babysit-pr/SKILL.md` there: the grant a "full send" request gives, the merge gate on the
latest commit, the rules for asking a user who isn't watching, and waiting with `pr-wait` under a
monitor. `.claude/skills/full-stop/SKILL.md` follows `skills/full-stop/SKILL.md`. The review
step uses this repo's `review` skill and a `verify-atlas` verifier in place of `sol-loop`, and T3
Code's own PR watching is left out.

MIT License — Copyright (c) 2026 Theo Browne

## langchain-ai/deepagents

`TODO_REMINDER` in `atlas/harness/prompt_text.py` rewords the plan hygiene rule of
`libs/deepagents/deepagents/profiles/harness/_openai_codex.py` (commit `e6d4fbf`): reconcile every
to-do item as done, blocked with a one-sentence reason, or cancelled before finishing.

MIT License — Copyright (c) LangChain, Inc.

## browser-use/browser-use

`PROBE` in `cloud_computer/cloud_computer/browser_settle.py` (a change counter that skips an
attribute rewritten with its value and repeated style writes within 200 ms, counts input events
and same-site frames, and names the document) and its settling rule (parsed, 80 ms quiet since the
input, no request under 1.5 s old in flight, a 0.8 s cap or 3 s while loading) and the
navigated / page changed / no change line adapt `PROBE_JS`, `settle()` and `_change()` of
browser-use 1.0.5's `browser_use/ax.py`. Atlas's probe runs in an isolated world rather than as
page globals, and also counts scrolling.

MIT License — Copyright (c) 2024 Gregor Zunic

## NousResearch/hermes-agent

The WebSocket JSON-RPC section that `scripts/gen_contracts.py` writes (an `RpcMethods` map of
`{ params; result }` per method, `RpcMethod = keyof RpcMethods`, and a map of event payloads)
follows the generated contract of Hermes's `scripts/gen_gateway_contracts.py` (commit
`517b5e1`).

The desktop's engine client (`desktop/src/renderer/api/engine-client.ts`) follows Hermes's
`apps/shared/src/json-rpc-gateway.ts` and `json-rpc-channel.ts` (commit `517b5e1`): a JSON-RPC
ping every 15 s with any inbound frame counting as life, a 45 s deadline measured from the last
frame once a ping is outstanding, and a last-seen `seq` per session. Its replay after a reconnect
follows `fetchReplay` and `dispatchIfNewer` there: `session.events.since` per session it follows,
an epoch that tells a restarted engine apart, and dispatch gated on `seq` so nothing shows twice.

The engine's replay buffer and epoch in `atlas/api/live_sessions.py` follow Hermes's
`tui_gateway/event_replay.py` (commit `517b5e1`): a ring of each session's latest events bounded
by count and bytes (512 events, 4 MiB), a process-wide cap that drops whole buffers past 64
sessions or 64 MiB while keeping each session's numbering, a watermark of what was dropped so a
client too far behind is told to refetch, and a replay epoch per process. Its bounded outbox per client follows
the per-peer mailboxes of `FanoutTransport` in `tui_gateway/transport.py` (256 frames or 4 MiB;
a peer past that is disconnected so it reconnects and replays), and `session.resume`'s snapshot
of the run going follows `_inflight_snapshot` in `tui_gateway/session_auto_continue.py`.

The main instructions' words in `atlas/harness/prompt_text.py` are rewritten from Hermes's (commit
`517b5e1`): `DEFAULT_SOUL` from `hermes_cli/default_soul.py` `DEFAULT_SOUL_MD`; `DOING_THE_WORK`
from `agent/prompt_builder.py` `TASK_COMPLETION_GUIDANCE`, `PARALLEL_TOOL_CALL_GUIDANCE` and
`OPENAI_MODEL_EXECUTION_GUIDANCE`; the surface sections from its `PLATFORM_HINTS` (`cli`,
`desktop`, `cron`); and `MEMORY` from `build_memory_guidance` (its no-skill-writing variant).
The zone named as
IANA name, abbreviation and UTC offset in `atlas/harness/rep_time.py` follows
`agent/system_prompt.py` `_zone_bits`.

Atlas's memory is Hermes's built-in memory (commit `517b5e1`): `atlas/memory/store.py` ports
`tools/memory_tool_store.py` (entries, caps, `old_text` matching, batch semantics, the per-turn
consolidation-failure cap, file lock, atomic writes, drift and unreadable-file guards, the
frozen prompt blocks and every result and error message) without its approval staging, its
`old_text` matching now in `atlas/memory/matching.py` and batch operations in
`atlas/memory/batch.py`; `atlas/memory/threats.py` ports `tools/threat_patterns.py` with Hermes's paths named for Atlas;
`atlas/tools/memory.py` ports `tools/memory_tool.py`'s schema (targets reworded for the rep),
argument checks and error messages. The tool loop follows Hermes too: `atlas/harness/messages.py`
ports the positional tool-call pairing of `agent/agent_runtime_helpers.py`
(`_pair_tool_calls_positionally`); `atlas/harness/budget.py` takes `MAX_ITERATIONS_SUMMARY_REQUEST`
from `agent/context_compressor.py`, reworded for a Check-in and for a Subagent's report at its own
limit (whose default of 250 is Hermes's `delegation.max_iterations`, with the outer default of 500
from `agent/iteration_budget.py`); `atlas/tools/registry.py` takes the unknown-tool,
invalid-arguments and failed-tool results of `agent/conversation_loop.py`,
`agent/tool_executor.py` and `tools/registry.py`. The reminder before a final answer while to-do
items are open (`atlas/harness/loop.py`) follows the stop gates of `agent/turn_stop_gates.py`:
the answer is kept as written and one more call continues the turn, once. A new Task continuing
its session's newest To-do list (`atlas/store/task_todos.py`, `continue_list`) follows
`run_agent.py`'s `_hydrate_todo_store`. The loop guardrails in `atlas/harness/loop_guards.py` port
`agent/tool_guardrails.py`: the thresholds of `ToolCallGuardrailConfig`, the counting of
`ToolCallGuardrailController` (`before_call`, `after_call`, `observe_call`,
`_detect_identical_cycle`), the texts of `_DECISION_MESSAGES`, `_IDENTICAL_CALL_NOTICE`,
`_IDENTICAL_CYCLE_NOTICE` and `_tool_failure_recovery_hint` reworded for Atlas, its tool sets
(`MUTATING_TOOL_NAMES`, `PROGRESS_RESET_TOOL_NAMES`, `FAILURE_TOLERANT_TOOL_NAMES`) with Atlas's
names, the poller exemption of `STALL_GUARD_REPEATABLE_TOOLS`, and the per-run web search cap
(`loop_web_search_cap`, `_DEFAULT_MAX_WEB_SEARCHES_PER_TURN`). `tests/api/test_ws_loop_guards.py`
rewrites the cases of `tests/agent/test_tool_guardrails.py` and
`tests/agent/test_tool_call_guardrail_runtime.py` as engine-socket scenarios, and
`tests/api/test_ws_todo_carry_over.py` the restore cases of `tests/agent/test_run_agent.py`.

Session titles in `atlas/harness/titles.py` follow Hermes's `agent/title_generator.py` (commit
`517b5e1`): the title prompt (`_TITLE_PROMPT_TEMPLATE`, its examples reworded for a sales agent),
reading the answer (`_extract_title_text`, `_clean_title`) and refusing example-echo and
greeting titles; asking again on a later message follows `maybe_auto_title`, and the
derived < llm < user precedence written as one
compare-and-swap (`atlas/store/sessions.py` `set_title`) follows `hermes_state_titles.py`
`_set_session_title`.

Stopping a run follows Hermes (commit `517b5e1`): `atlas/harness/control.py` and
`atlas/harness/loop.py` abort the model call in flight as `agent/interrupt_control.py`
`InterruptControlMixin.interrupt` does, keep what it streamed as an assistant message marked
interrupted as `agent/turn_api_call.py` `handle_api_interrupt` does, and answer each call left
without a result with the cancelled and skipped results of `agent/tool_executor.py`
(`_append_skipped_tool_results`, `_execute_tool_calls_sequential`), worded with
`interrupt_skip_wording` for an explicit stop; `session.interrupt` follows
`tui_gateway/methods_session_interrupt.py`.

Corrections follow Hermes's default busy mode (commit `517b5e1`): `prompt.submit` to a busy
session redirects as `tui_gateway/session_auto_continue.py` `_handle_busy_submit` does, and
`atlas/harness/control.py` `RunControl.correct` follows `agent/interrupt_control.py` `steer`
(wait for the step going); its `redirect` (cut the model call in flight
short) and the answer status `redirected` it gave are no longer used. A correction after tool results is its own user
message, as `agent/prompt_builder.py` `steer_user_row` adds one, without its steering markers,
and a call a correction cut short is answered with `interrupt_skip_wording`'s "User sent a new
message", said of the user.

The full-text index over messages, migration
`atlas/store/migrations/202610091900_index_messages_for_search.sql`, follows Hermes's
`hermes_state_common.py` `FTS_SQL` (commit `517b5e1`): an external-content FTS5 table read through
a view that keeps tool output to its first 8,192 characters, synced by insert, delete and update
triggers that write the same projection.

The `session_search` tool, `atlas/tools/session_search.py` with its reads in
`atlas/store/session_search.py`, ports Hermes's `tools/session_search_tool.py` (commit `517b5e1`):
its four shapes (discover, read, scroll, browse), their limits, windows, bookends and content
caps, the demotion of scheduled sessions, its schema and result wording reworded for the rep, and
the anchored window of `hermes_state_search.py` `get_anchored_view` and
`hermes_state_messages.py` `get_messages_around`.

Atlas's file tools follow Hermes's (commit `517b5e1`): `atlas/tools/file_tools.py` and the cloud
computer's `cloud_computer/cloud_computer/files.py` take the names, parameters and `N|text`
lines of `tools/file_tools.py` (`read_file`, `search_files`, `write_file`, `patch`), the first
words of `read_file`'s description, the rule that a file is written over only once it was read
(`tools/file_tools_write_guards.py`), and the line-trimmed fallback among `tools/fuzzy_match.py`'s
strategies. The Notepad's pages (`atlas/tools/notepad_files.py`) keep that rule per task, with the
words of `_stale_write_refusal` there, reworded for a page, and patch with the same line-trimmed
fallback. A long result saved whole, its start and end sent with a footer saying where to read
on (`atlas/tools/saved.py`, `atlas/store/saved_results.py`), follows
`tools/web_tools_truncate.py`. The key and token shapes in `atlas/credential_shapes.py`, shared by
`atlas/tools/untrusted.py` URL refusal and `atlas/text_security.py` disclosure scrubbing, follow
`agent/redact.py`, each standing alone.

Compression in `atlas/harness/compression.py` follows Hermes's in-place compaction (commit
`517b5e1`): the recent tail kept verbatim (a 25K-token budget that whole messages may overrun by
half, never starting between a tool call and its results, anchored to the latest user message),
the summarizer's labelled records with per-message and total input caps and its summary budget
from `agent/context_compressor.py`; the overflow retry and the system prompt rebuilt at the
boundary from `agent/conversation_compression.py`; and compacting the old rows while storing the
summary in one transaction from `hermes_state_messages.py` `archive_and_compact`. Its texts in
`atlas/harness/compression_text.py` are drawn from Hermes's and rewritten for Atlas: `SUMMARY_PREFIX`,
`_SUMMARY_END_MARKER`, the summarizer preamble, section template and update request of
`_build_summary_prompt` and `_summary_template_sections`, and `_temporal_anchoring_rule`; the
`status.update` kinds `compacting` and `compacted` follow `tui_gateway/server.py`
`_status_update`. Pricing the next request by the provider's measured input plus what was sent
since, never raised to a character count, with encrypted reasoning left out of the character
estimate, follows `agent/usage_anchor.py` and `agent/model_metadata.py`
`strip_opaque_replay_items` (commit `ecac27c`); naming the task Atlas is on now apart from the
older requests in the compacted turns follows the Historical Task Snapshot of
`agent/context_compressor.py`. Asking OpenAI for reasoning summaries (`reasoning.summary`), whose
headings the step line shows, follows `agent/transports/codex.py`. Writing the Task note into the conversation
once, when the model must hear it, instead of rebuilding it after the history, follows
`agent/turn_context.py` `build_api_messages` and `agent/turn_iteration_prep.py`. Letting `session_search` find the current session's compacted messages and
keeping the summary out of its bookends follows `tools/session_search_tool.py`.

MIT License — Copyright (c) 2025 Nous Research

The cloud computer's Screen input filter, `RfbClientFilter` in `cloud_computer/cloud_computer/
screen.py`, follows Hermes's `tools/bot_desktop/rfb_filter.py` (commit `517b5e1`): a stream parser
over the viewer's RFB bytes that frames each client message (RFC 6143 §7.5, TigerVNC's
EnableContinuousUpdates, Fence and SetDesktopSize, QEMU's Extended KeyEvent), forces the shared
flag, caps a declared clipboard at 256 KiB, drops input messages from a viewer who doesn't hold
control, and fails closed on a message it can't frame. Its socket-only Xvnc behind a single-use
ticket follows the Bot Desktop's `tools/bot_desktop/launcher.sh` and `hermes_cli/web_routers/
display.py`.

## The coding skills of Atlas's coding agent

The skills OpenCode is given on the cloud computer, `cloud_computer/coding_agent/skills/`, copy
and adapt text from four MIT projects; each skill's `PROVENANCE.md` names its sources, what
changed and the notices that follow.

- `systematic-debugging`, `test-driven-development`, `spike`, `simplify-code` and `code-review`
  (from `requesting-code-review`) are Hermes Agent's skills of the same names under
  `skills/software-development/` (commit `ecac27c`), rewritten for OpenCode working unattended in a
  job's repository. Hermes adapted the first two and `requesting-code-review` from
  obra/superpowers, and `spike` from GSD's `/gsd-spike` workflow.
- `fix-ci` (joining `fix-ci` and `loop-on-ci`) and `fix-merge-conflicts` are Cursor Team Kit's
  skills (`cursor-team-kit/skills/` at commit `9580c23`, the licence in `cursor-team-kit/LICENSE`),
  rewritten the same way; `code-review` takes lines from its `review-and-ship` and `simplify-code`
  takes its `deslop`'s focus areas.

MIT License — Copyright (c) 2025 Nous Research (NousResearch/hermes-agent)

MIT License — Copyright (c) 2025 Jesse Vincent (obra/superpowers)

MIT License — Copyright (c) 2025 Lex Christopherson (gsd-build/get-shit-done)

MIT License — Copyright (c) 2026 Cursor (cursor/plugins, cursor-team-kit)

## shadcn/ui

`desktop/src/renderer/components/ui/button.tsx`, `dialog.tsx` and `dropdown-menu.tsx` (the
new-york-v4 registry, read 2026-10-09; Button without `asChild`, its variants since replaced by
old Atlas's keys; the dialog and menu restyled in old Atlas's paper look) and the `cn` helper in
`desktop/src/renderer/lib/utils.ts`.

MIT License — Copyright (c) 2023 shadcn

## Mozilla pdf.js

The `.pdf-text-layer` rules in `desktop/src/renderer/app/files/pdf-preview.css` (the text layer's
scale variables and its rotate-and-scale transform) follow `.textLayer` in pdf.js's
`web/pdf_viewer.css` (pdfjs-dist 6.4.299), by way of old Atlas's `styles/pdf-preview.css`.

Copyright 2014 Mozilla Foundation. Licensed under the Apache License, Version 2.0 (the
"License"); you may not use this file except in compliance with the License. You may obtain a copy
of the License at http://www.apache.org/licenses/LICENSE-2.0. Unless required by applicable law or
agreed to in writing, software distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the License for the
specific language governing permissions and limitations under the License.

## Jakub Antalik, "Thinking orbs"

`desktop/src/renderer/components/orb/orb-dots.ts`: the dotted orb's geometry and depth shading
(https://github.com/Jakubantalik/thinking-orbs), by way of old Atlas's vendored engine, drawn as
one still frame. `desktop/src/renderer/app/capsule/orb/lattice.ts` and `motion.ts`: the same
geometry and shading, and old Atlas's lattice runner over it, for the capsule's moving orb.

MIT License — Copyright (c) 2026 Jakub Antalik

## python-oxmsg

The engine reads Outlook `.msg` email files with python-oxmsg 0.0.2
(https://github.com/scanny/python-oxmsg), a dependency in `pyproject.toml`, in
`atlas/integrations/email_file_text.py`. `tests/integrations/fixtures/tutanota-reply.msg` and
`html-only.msg` are its test files `tests/test_files/message.msg` and `no-attachments.msg`,
copied unchanged and renamed.

MIT License — Copyright (c) 2024 Steve Canny

python-oxmsg reads the file through olefile 0.47 (https://github.com/decalage2/olefile), BSD
2-Clause License, Copyright (c) 2005-2023 Philippe Lagadec: redistributions must retain this
notice and its disclaimer, which are in the package's `LICENSE.txt`.

## ayghri/i-have-adhd

`skills/adhd-friendly-responses/SKILL.md` is an "ADHD-friendly agent responses" skill adapted
from ayghri/i-have-adhd (https://github.com/ayghri/i-have-adhd).

MIT License — Copyright (c) 2026 Ayoub Ghriss

## remorses/playwriter

`desktop/src/renderer/app/screen/page-view.ts` (painting only the newest frame of Atlas's
Chrome's page) and `page-input.ts` (where a press lands on a letterboxed picture, and a wheel's
turn in CSS pixels) adapt `website/src/components/cdp-screencast.tsx` from
https://github.com/remorses/playwriter (commit 00ccfe36), with no Chrome protocol in the renderer.

MIT License — Copyright (c) 2026 Tommy D. Rossi

## microsoft/vscode-edge-devtools

`desktop/src/renderer/app/screen/page-input.ts` (the modifier bits, mouse buttons and click
counts, and which keys go to the page) adapts `src/screencast/input.ts` from
https://github.com/microsoft/vscode-edge-devtools (commit 3dd9d562).

MIT License — Copyright (c) Microsoft Corporation. All rights reserved.

## snakers4/silero-vad (Dictate and Compose's voice detector)

Atlas downloads Silero VAD v6.2's ONNX model (`src/silero_vad/data/silero_vad.onnx` at commit
`5cd7945`, tag v6.2.3) into the profile's `models/` folder, checked against the size and SHA-256
pinned as `VOICE_DETECTOR` in `atlas/speech_models.py`; it is not in this repository or the app.
`atlas/voice/voice_detector.py` runs it as Silero's own `OnnxWrapper` does (each 512-sample window
with the 64 samples before it). Source: https://github.com/snakers4/silero-vad.

MIT License — Copyright (c) 2020-present Silero Team

The engine runs it with ONNX Runtime (https://github.com/microsoft/onnxruntime), a dependency in
`pyproject.toml` used as installed, MIT License, Copyright (c) Microsoft Corporation.

## BAAI/bge-base-en-v1.5 and BAAI/bge-small-en-v1.5 (local skill embeddings)

When a self-hosted user downloads a local embedding model in Settings › Models › Embeddings, Atlas
downloads the quantized ONNX conversion and vocabulary (`onnx/model_quantized.onnx` and `vocab.txt`)
from `Xenova/bge-base-en-v1.5` (commit `4d6cd88e18e51a5e020c2c305726d76ada9c03cf`) or
`Xenova/bge-small-en-v1.5` (commit `ea104dacec62c0de699686887e3f920caeb4f3e3`) into the profile's
`models/embeddings/` folder, checked against the sizes and SHA-256 hashes pinned in
`atlas/embedding_models.py`; neither model is bundled in this repository or the app. Sources:
https://huggingface.co/BAAI/bge-base-en-v1.5, https://huggingface.co/BAAI/bge-small-en-v1.5,
https://huggingface.co/Xenova/bge-base-en-v1.5, https://huggingface.co/Xenova/bge-small-en-v1.5.

MIT License — Copyright (c) 2023 Beijing Academy of Artificial Intelligence (BAAI)

## xtermjs/xterm.js (`@xterm/xterm` and `@xterm/addon-fit`)

Atlas Code's embedded interactive PTY terminal (`desktop/src/renderer/app/session/CodePtyTerminal.tsx`)
renders ANSI terminal output and fits its grid to the pane using `@xterm/xterm` and `@xterm/addon-fit`
(https://github.com/xtermjs/xterm.js), dependencies in `desktop/package.json`.

MIT License — Copyright (c) 2017-2019, The xterm.js authors; Copyright (c) 2014-2016, SourceLair
Private Company; Copyright (c) 2012-2013, Christopher Jeffrey

---

### MIT License (applies to every entry above)

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
associated documentation files (the "Software"), to deal in the Software without restriction,
including without limitation the rights to use, copy, modify, merge, publish, distribute,
sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT
NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT
OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

---

## Simple Icons

The vendor logos in `desktop/src/renderer/app/connectors/connector-logos.ts` (each mark's SVG path)
are from the Simple Icons set (https://simpleicons.org): the original set by way of
old Atlas's `views/atlas/ConnectorsLogos.ts`, the rest from release 16.38.0; Slack, LinkedIn,
Microsoft, Canva, Salesforce, Twilio and Dataverse come from its 11.x releases. Each logo stays
its owner's trademark.

CC0 1.0 Universal: dedicated to the public domain; no permission or notice is required.

## Unicode CLDR (windowsZones.xml)

`atlas/integrations/windows_zones.py` holds the Windows time zone names and the IANA zone each
stands for (territory "001") from CLDR's `common/supplemental/windowsZones.xml`, release 46
(https://github.com/unicode-org/cldr).

Unicode License v3: Copyright © 1991-2024 Unicode, Inc. Permission is hereby granted, free of
charge, to any person obtaining a copy of data files and any associated documentation (the "Data
Files") or software and any associated documentation (the "Software") to deal in the Data Files
or Software without restriction, including without limitation the rights to use, copy, modify,
merge, publish, distribute, and/or sell copies of the Data Files or Software, and to permit
persons to whom the Data Files or Software are furnished to do so, provided that either (a) this
copyright and permission notice appear with all copies of the Data Files or Software, or (b) this
copyright and permission notice appear in associated Documentation. THE DATA FILES AND SOFTWARE
ARE PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED
TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT OF
THIRD PARTY RIGHTS. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR HOLDERS INCLUDED IN THIS NOTICE BE
LIABLE FOR ANY CLAIM, OR ANY SPECIAL INDIRECT OR CONSEQUENTIAL DAMAGES, OR ANY DAMAGES WHATSOEVER
RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER
TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THE DATA FILES OR
SOFTWARE. Except as contained in this notice, the name of a copyright holder shall not be used in
advertising or otherwise to promote the sale, use or other dealings in these Data Files or
Software without prior written authorization of the copyright holder.

## pillow-heif (optional `heic` extra)

The engine optionally opens HEIC and HEIF pictures (an iPhone's photos) with pillow-heif
(https://github.com/bigcat88/pillow_heif), declared under `[project.optional-dependencies].heic`
in `pyproject.toml` and loaded conditionally in `atlas/pictures.py`. Its source is BSD 3-Clause
License, Copyright (c) 2021-2023, Pillow-Heif contributors. Its binary wheels bundle these
libraries, and as a whole are GPLv2 for that reason:

- libheif (https://github.com/strukturag/libheif), LGPLv3;
- libde265 (https://github.com/strukturag/libde265), LGPLv3;
- x265 (https://github.com/Multicorewareinc/x265), GPLv2.

Their licences are in the installed package's `LICENSE.txt` and `LICENSES_bundled.txt`. Because
`pillow-heif` is an optional extra, it is not installed by default, not bundled in the desktop app,
and not installed in the Apache-2.0 Docker image (`Dockerfile`). Users who want HEIC support can
install it explicitly with `uv sync --extra heic`.

## PyAV

The engine reads and writes a meeting's audio while it subtracts speaker bleed from its microphone
channel (`atlas/voice/bleed.py`) with a dependency in `pyproject.toml`, used as installed with
nothing copied:

- PyAV 19 (https://github.com/PyAV-Org/PyAV), BSD 3-Clause License, Copyright retained by the
  PyAV contributors. Its wheels dynamically link FFmpeg (https://ffmpeg.org), LGPLv2.1 or later,
  and the codec libraries its wheel lists, each under its own licence, in the installed package's
  `licenses/` folder.

PyAV is not bundled in the desktop app; engine installs and Docker builds retain the installed
package's `licenses/` files verbatim and users may replace or relink the LGPL FFmpeg libraries
inside the Python environment.

## Fonts

`desktop/src/renderer/assets/fonts/`: Hanken Grotesk (`hanken-grotesk-400.woff2`,
`hanken-grotesk-500.woff2`, `hanken-grotesk-700.woff2`), Copyright 2021 The Hanken Grotesk Project
Authors (https://github.com/marcologous/hanken-grotesk), under the SIL Open Font License, Version
1.1. The licence is beside the files, in `HankenGrotesk-OFL.txt`. It is the face of the
web pages a self-hosted Atlas serves, and of a build made with no way to reach Fontshare.

The desktop app and Atlas's own website carry Satoshi, Copyright Indian Type Foundry, under the ITF
Free Font License 2.0 (https://www.fontshare.com/licenses/itf-ffl), which allows embedding it in an
app and serving it with one's own pages, and not sharing its files. So they are not in this
repository, its web bundle or its Docker image: `desktop/brand-font.ts` fetches them from Fontshare
as Atlas is built.

`desktop/resources/picture-fonts/`: the typefaces a picture Atlas draws in code can name, each the
Latin subset Google Fonts serves, unchanged. Archivo, Bricolage Grotesque, Jost, Fraunces, Bodoni
Moda, EB Garamond, Rubik Mono One, Poiret One, Fredoka, Caveat and JetBrains Mono are under the SIL
Open Font License, Version 1.1; Ultra and Yellowtail are under the Apache License, Version 2.0. Each
licence, with its copyright line, is in `desktop/resources/picture-fonts/licenses/`.

## Vendor skills under open licences

Some connector skills are a vendor's own skills for its product, copied from the vendor's public
repository with tool, path and product names changed to Atlas's. Each package's `SOURCE.json`
links the upstream folder at the commit it came from.

- Ramp (ramp-public/cursor-plugin): 14 `ramp-*` skills. MIT License, Copyright (c) 2026 Ramp
  Business Corporation.
- ActiveCampaign (ActiveCampaign/activecampaign-plugin): 6 `activecampaign-*` skills. MIT
  License, Copyright (c) 2026 ActiveCampaign, LLC.
- Airtable (Airtable/skills): 8 `airtable-*` skills. MIT License, Copyright (c) 2026 Airtable.
- Dataverse (microsoft/Dataverse-skills): 8 `dataverse-dv-*` skills. MIT License, Copyright (c)
  Microsoft Corporation.
- FullEnrich (FullEnrich/fullenrich-skills): 9 `fullenrich-full-*` skills. MIT License,
  Copyright (c) 2026 FullEnrich.
- Atlassian Forge (atlassian/forge-skills): `atlassian-forge-app-builder`,
  `atlassian-forge-connector` and `atlassian-forge-security-review`, under the Apache License,
  Version 2.0 (https://www.apache.org/licenses/LICENSE-2.0), as their frontmatter declares.

The MIT License text for Ramp, ActiveCampaign, Airtable, Dataverse and FullEnrich above, each
under its own copyright line:

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
associated documentation files (the "Software"), to deal in the Software without restriction,
including without limitation the rights to use, copy, modify, merge, publish, distribute,
sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT
NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT
OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## Hosted connector catalog metadata

The hosted catalog's names, capability summaries and endpoint facts were reconciled from the
vendors' public connector manifests, with pinned vendor manifest URLs and
independent public protocol/authentication probes; runtime metadata retains its source pointer. Vendor product names
and descriptions belong to their respective owners. The internal Atlas usage/workflow guides
are newly authored for Atlas's supported execution path. This change copies no vendor server
implementation, vendor's full SKILL.md body, supporting executable or another app's OAuth client.

## browser-use/browser-use

`cloud_computer/cloud_computer/browser_startup.py` preserves the page-only focus rule from
`BrowserSession.get_or_create_cdp_session` in browser-use 0.13.11. Atlas adds a bounded attachment
wait and omits the redundant debugger-resume call. Browser field feedback also adapts the
accepted-value/autocomplete pattern of its Tools input wrapper while retaining Atlas guards. Reconnect failure/cancellation cleanup is a focused adaptation of commit
`ccd22fef47a1a36e0c4596fef5db73a5117b9d06` (#6102), keeping the pinned0.13.11 success
path and Atlas readiness adapter. Private existing-target reattachment adapts the 0.13.11
reconnect setup while refusing target creation and fallback-tab selection.
`cloud_computer/cloud_computer/browser_page_view.py` writes the page view in the shape of
browser-use 1.0.5's accessibility list (`browser_use/ax.py`, `state()`): its line per control
(`[id] role "name" = value` and states), `## ` headings, visible text joined between controls, a
label dropped when it repeats the control's name, a native select's first options, and `*`
before a control new since the last look; it renders 0.13.11's captured tree instead of the
accessibility tree. Its date-picker format hint follows 0.13.11's serializer
(`_build_attributes_string`). Source: https://github.com/browser-use/browser-use.

MIT License

Copyright (c) 2024 Gregor Zunic

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## anomalyco/opencode (OpenCode)

Atlas's coding agent is OpenCode, installed from npm (`@opencode/cli` and its platform packages,
at the version and checksums `cloud_computer/coding_agent/package-lock.json` pins) on each
cloud computer, and on a Mac on its first coding job, and run unchanged as a server for each coding
job (`cloud_computer/cloud_computer/opencode.py`, `desktop/src/main/coding-jobs/opencode.ts`).
No OpenCode code is copied into this repository. Source: https://github.com/anomalyco/opencode
(formerly sst/opencode).

MIT License

Copyright (c) 2025 opencode

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## badlogic/pi-mono (@mariozechner/pi-coding-agent)

Atlas's default coding agent is Pi (`@mariozechner/pi-coding-agent`), installed from npm at the
version and SHA-512 integrity `cloud_computer/pi/package-lock.json` pins on each cloud computer
and on a user's computer on its first Pi coding job, and run unchanged as an RPC subprocess
(`cloud_computer/cloud_computer/pi.py`, `desktop/src/main/coding-jobs/pi-install.ts`). No Pi
source code is copied into this repository. Source: https://github.com/badlogic/pi-mono.

- License: [MIT License](https://github.com/badlogic/pi-mono/blob/main/LICENSE), copyright Mario
  Zechner and contributors.

## Official API schemas and documentation for the nine-connector batch

The runtime catalogs in `atlas/integrations/catalogues/` adapt endpoint,
parameter and response facts from public vendor API schemas into Atlas's bounded operation sets. Original Atlas guides and
transports accompany those catalogs; no vendor account identity, OAuth client, credential,
vendor SDK implementation or vendor executable script is included in this batch.

Product names, schema descriptions and documentation excerpts remain their owners' material:

- Exa: `exa-spec.yaml`, from https://exa.ai/docs/exa-spec.yaml.
- Apify: `apify-openapi.json`, from https://docs.apify.com/api/openapi.json. Its `info.license`
  declares Apache License 2.0: https://www.apache.org/licenses/LICENSE-2.0.html. An exact license
  copy and hash are retained as `sources/APACHE-2.0.txt` and `sources/license-provenance.json`.
- AgentMail: `agentmail-openapi.json`, from https://docs.agentmail.to/openapi.json.
- Bright Data: the `brightdata-*-openapi` snapshots, extracted from the official REST API
  documentation at https://docs.brightdata.com/api-reference/. Retained scraper job schemas are
  historical research evidence; this batch implements only SERP and Web Unlocker.
- Glean: `glean-client-selected.json` and `glean-result-details.json`, selected from
  https://gleanwork.github.io/open-api/specs/final/client_rest.yaml. The repository is
  https://github.com/gleanwork/open-api; its package metadata declares MIT. The retained schema
  excerpts do not contain a license field, so no different license is inferred for them.
- Twilio: `twilio-selected.json`, selected from
  https://github.com/twilio/twilio-oai/blob/main/spec/json/twilio_api_v2010.json. The repository's
  MIT notice is reproduced below.
- Meta: the official WhatsApp Business Postman requests and Meta-owned SDK schema/version facts
  cited in `research-messaging-books.md` informed the original bounded Graph v26.0 catalog and
  callback handling. No Meta SDK executable or archived webhook type file was copied. SDK source
  consulted: https://github.com/facebook/facebook-python-business-sdk and
  https://github.com/WhatsApp/WhatsApp-Nodejs-SDK.

The Exa, AgentMail and Bright Data snapshots do not declare a license in their retained schema
metadata. This notice records attribution and provenance; it does not relicense vendor material
or grant an API account, business permission, paid allocation or service access.

Twilio OpenAPI: MIT License

Copyright (C) 2023, Twilio, Inc. <help@twilio.com>

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies
of the Software, and to permit persons to whom the Software is furnished to do
so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## cyrb53

`desktop/src/shared/request-keys.ts` names each user intent with `digest`, a copy of cyrb53, a
53-bit string hash.

- Source: [bryc/code, `jshash/experimental/cyrb53.js`](https://github.com/bryc/code/blob/master/jshash/experimental/cyrb53.js),
  copyright 2018 bryc.
- License: public domain (or MIT if needed), as the file states; attribution appreciated.

## Bombadil

verify-atlas's `explore` runs Bombadil, a development dependency (`@antithesishq/bombadil`, pinned
in `desktop/package.json`), on a throwaway run. `.claude/skills/verify-atlas/explore/atlas.ts`
re-exports its default browser properties and actions, and its filter that keeps clicks off some
elements follows the manual's "Transforming action generators" example.

- Source: [antithesishq/bombadil](https://github.com/antithesishq/bombadil), copyright 2024 Antithesis.
- License: [MIT](https://github.com/antithesishq/bombadil/blob/main/LICENCE).

## Tear

The desktop's generated tests use `@anomaly/tear` 0.3.1 as a development dependency.
The installed package includes its MIT license.

- Source: [anomalyco/tear](https://github.com/anomalyco/tear), copyright 2026 Anomaly.
- License: [MIT](https://github.com/anomalyco/tear/blob/dev/LICENSE).

## Claude Agent SDK

A Self-hosted Atlas's chat on the user's Claude subscription
(`atlas/harness/claude_turns.py`) runs through the Claude Agent SDK for Python 0.2
(`claude-agent-sdk`, a dependency in `pyproject.toml`), used as installed, nothing copied.

- Source: [anthropics/claude-agent-sdk-python](https://github.com/anthropics/claude-agent-sdk-python),
  copyright Anthropic, PBC.
- License: MIT, in the installed package's `LICENSE`. Its use is governed by Anthropic's Commercial
  Terms of Service, as its README says. Its wheels bundle Claude Code, which comes under those
  terms, not the MIT License; the runner starts the user's own `claude` when it is on the path.

## Contributor Covenant

`CODE_OF_CONDUCT.md` is the Contributor Covenant, version 2.1, word for word but for its
reporting address, which names support@esoteria.ai.

- Source: [Contributor Covenant](https://www.contributor-covenant.org/version/2/1/code_of_conduct.html),
  copyright Coraline Ada Ehmke and contributors.
- License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/).

## FIRST's CVSS v4.0 calculator

`scripts/cvss_scores.py`, which scores the CVSS v4.0 vectors of the advisories the dependency
check reads (`scripts/check_advisories.py`), ports FIRST's reference calculator's scoring
(`cvss_score.js`) to Python and carries its data: the MacroVector scores (`cvss_lookup.js`), the
highest vectors of each EQ level (`max_composed.js`) and their depths (`max_severity.js`).

- Source: [FIRSTdotorg/cvss-v4-calculator](https://github.com/FIRSTdotorg/cvss-v4-calculator),
  copyright 2023 FIRST.ORG, Inc., Red Hat, and contributors.
- License: BSD 2-Clause License, the full text in `scripts/cvss_scores.py`.

## Connector brand marks

`desktop/src/renderer/app/connectors/connector-logos.ts` inlines single-color SVG paths from
[simple-icons](https://github.com/simple-icons/simple-icons) (CC0 1.0 Universal), including
Intercom and Typeform alongside the rest of the catalog.

`desktop/src/renderer/assets/connector-icons/` bundles monochrome WebP marks derived from each
connectable service's own published site icon so the Connectors page identifies third-party
services uniformly without network requests. All product names, logos, and brand marks remain the
property of their respective owners and are included solely for nominative identification.

## LiteParse, PDFium, Tesseract, and Leptonica (local PDF parsing and OCR)

Atlas depends on `liteparse` (`pyproject.toml`) for local spatial PDF extraction and offline CPU
OCR inside `atlas/integrations/file_parse.py`.

- `liteparse` (`run-llama/liteparse`): Apache License 2.0.
  Source: https://github.com/run-llama/liteparse.
- Bundled native libraries inside `liteparse` wheels:
  - Google PDFium (`libpdfium`): Apache License 2.0 and BSD 3-Clause License.
  - Tesseract OCR (`tesseract-rs` / `tesseract`): Apache License 2.0.
  - Leptonica: BSD 2-Clause License.
- On-demand OCR language data (`eng.traineddata`, downloaded once into `~/.atlas/models/tessdata/`
  and verified by pinned byte length and SHA-256 in `atlas/ocr_models.py`, not bundled in this
  repository): Tesseract `tessdata_best`, Apache License 2.0.
  Source: https://github.com/tesseract-ocr/tessdata_best.

## smolvm microVM runtime (self-hosted cloud computer)

When the user runs `atlas cloud-computer smolvm` without `smolvm` already on `PATH`, Atlas
downloads the official `smolvm` v1.41.1 release archive on demand into `~/.atlas/smolvm/` and
checks its exact size and SHA-256 against the pins in `atlas/smolvm_runtime.py`. Nothing from
`smolvm` is bundled in this repository or in Atlas's Python dependencies.

- Source: [smol-machines/smolvm](https://github.com/smol-machines/smolvm/releases/tag/v1.41.1)
  (Apache License 2.0).
- Bundled components carried inside upstream `smolvm` release archives (see upstream
  `THIRD-PARTY-NOTICES.md` inside each archive for full license texts):
  - `libkrun` (`smol-machines/libkrun`, Apache License 2.0).
  - `libkrunfw` (`smol-machines/libkrunfw`, LGPL-2.1-only library + GPL-2.0-only guest Linux kernel).
  - `virglrenderer` (MIT), `libepoxy` (MIT), and `MoltenVK` on macOS (Apache License 2.0).
  - `agent-rootfs` (Alpine Linux minirootfs, `crun` GPL-2.0-or-later / `libcrun` LGPL-2.1-or-later /
    `argp-standalone` LGPL-2.0-or-later, `crane` Apache License 2.0, Mesa Venus guest driver MIT).

## Kokoro-82M ONNX and Misaki lexicons

Atlas downloads Kokoro-82M quantized ONNX weights and voice embeddings on demand into the user's
local profile (`atlas/tts_models.py`, `atlas/local_tts.py`) to speak voice memos locally, alongside
the Misaki US/UK English pronunciation lexicons. Nothing is vendored in this repository; each file
is fetched from upstream and verified by pinned size and SHA-256.

- Kokoro-82M model weights: [hexgrad/Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M)
  (Apache License 2.0); ONNX export assets from
  [thewh1teagle/kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) (MIT License).
- Misaki English lexicons (`us_gold.json`, `us_silver.json`, `gb_gold.json`, `gb_silver.json`):
  [hexgrad/misaki](https://github.com/hexgrad/misaki) (Apache License 2.0).

## can1357/oh-my-pi (hashline anchor editing concept)

Atlas Code's line-hash edit anchoring (`atlas/code_hashline.py` and
`desktop/src/main/code-tools/hashline.ts`) adopts the hashline `<line>:<hash>` edit anchoring
pattern pioneered by `oh-my-pi` (OMP), implemented clean-room in Python and TypeScript with no
upstream source code copied.

- Reference project: [can1357/oh-my-pi](https://github.com/can1357/oh-my-pi), MIT License.

## Grok Bot Marketplace Templates

`atlas/marketplace_templates/` and the verbatim template skill packages under `skills/` (marked
`"exact_copy": true` in each package's `SOURCE.json`) are generated by
`scripts/sync_grokbot_templates.py` from the public Grok Bot marketplace snapshot captured on
2026-12-20 (`grok.com/marketplace`, 96 bots included; Proto Bot and 5 cloud-coding-agent skills
omitted). Every template's profile, memories, skills, routines, and creator attribution stay
verbatim as published by their original authors (Grok Bot Team and community creators, recorded
on each bot entry in `atlas/marketplace_templates/index.json`). All third-party bot templates,
names, and texts remain under their respective owners' rights and terms.

## salesforce/salesforce-skills

The 39 bundled Salesforce sales skills under `skills/salesforce-*/` are imported from
[salesforce/salesforce-skills](https://github.com/salesforce/salesforce-skills) at commit
`2d7895ac876ce523b3168a08151e0909450d47ab` (`plugins/salesforce-headless-360/skills/`). Each
package namespaces its folder and frontmatter `name` with the `salesforce-` prefix (keeping
`salesforce-hygiene-check` as-is), retains its upstream body and supporting files verbatim, and
carries `SOURCE.json` provenance alongside a copy of the upstream `LICENSE.txt`.

- Source: [salesforce/salesforce-skills](https://github.com/salesforce/salesforce-skills/tree/2d7895ac876ce523b3168a08151e0909450d47ab/plugins/salesforce-headless-360/skills),
  Copyright (c) 2026 Salesforce, Inc.
- License: [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0) (full text retained in
  each package's `LICENSE.txt`).
