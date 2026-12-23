# Plans: what is left, and carrying on with another AI

A user with a Claude and a ChatGPT plan sees how much of each is used before it runs out, and work
carries on when they switch or one does (`docs/adr/2026-12-22-work-carries-on-with-another-ai.md`,
`docs/adr/2026-12-22-atlas-shows-what-is-left-of-each-plan.md`,
`docs/adr/2026-12-23-a-chat-waits-out-a-limit.md`).

`$V up --fixture two-plans` has both: the real Codex with OpenAI stood in for, and a stand-in Claude
Code with a made-up account. `chatgpt-plan-engine.py` says how to put `codex` in `.verify/codex/`.
Change what a plan says with `ATLAS_HOME=.verify/<run>/home uv run python
.claude/skills/verify-atlas/two-plans-engine.py --set claude.used=[12,84]` (also `chatgpt.used`,
`<plan>.limited=true`, `<plan>.limited_for=<seconds>`); a figure shows within a minute. `claude.live=true` sends Claude's turns to the
real Claude Code on this computer, on the plan signed in there.

## Sub-features

- `plans-ring` `button "Usage"` beside the message box, on Home too, opens `dialog "Usage details"`: `region "Claude plan"` and `region "ChatGPT plan"`, each limit a `meter` with `<n>% used` and `Resets <when>`, the one answering marked `In use`. From 80% the ring itself shows the plan.
- `plans-settings` Settings › `Models` › `Language` shows the same under each connected plan (`region "Claude limits"`). `rpc model_key.usage` reads the figures.
- `plans-cannot-say` a plan whose program can't answer says `<Plan> can't say how much is used right now.`, with no figure.
- `plans-switch-chat` `Choose model` says how much of each plan is used; a model of the other plan picked in the middle of a chat answers next, knowing the first question.
- `plans-chat-limit` a chat pinned to a plan's model is answered by the other plan at its limit; the picker reads `ChatGPT for now`.
- `plans-switch-code` in Atlas Code, `button "Harness"` switches Claude Code to Codex and back. The next one is told what it missed, and one switched back to only that.
- `plans-at-limit` Settings › `Models` › `radiogroup "When a plan runs out"`: `Switch`, `Wait`, `Ask me`.
- `plans-limit-card` `region "Claude is at its limit"` stands in for the reply: when it resets, `Carry on with ChatGPT`, `Wait until <time>`, `Try now`, `Stop`. On `Wait`, or on `Switch` with both plans used up, it goes on by itself at the reset: `--set claude.limited_for=40`.
- `plans-code-limit` in Atlas Code the card offers `Carry on with <program>` for each here with room. The same turn goes on there.
- `plans-took-over` a line across the reply where another AI took over: `Claude is at its limit until <time>. ChatGPT takes it from here`. It stays after a reload.

## Gotchas

- A plan Atlas met the limit of stays limited until its reset, whatever `--set` says later: start a fresh run for another case.
- What the stand-ins say isn't a model's judgment. `evals/code_handover` tests that on a real Claude Code.
- Not driven: Antigravity signed in to a Gemini plan, a real ChatGPT plan, a Mac, Windows.
