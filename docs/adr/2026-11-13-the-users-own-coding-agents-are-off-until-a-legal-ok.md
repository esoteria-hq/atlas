# The user's own coding agents are off until a legal OK

A coding job can go to Atlas's coding agent or to the user's own Claude Code or Codex, on the cloud
computer or the user's Mac. On the Mac the user's own Claude Code runs under their own sign-in,
which can be their Claude subscription. Anthropic's terms say "Unless previously approved,
Anthropic does not allow third party developers to offer claude.ai login or rate limits for their
products". OpenAI's terms for Codex's ChatGPT sign-in haven't been checked yet. So until the
developer has a legal OK for each, both stay off.

Each has one switch in `~/.atlas/config.yaml`, off unless set to `on`:

```yaml
coding_agents:
  claude_code: on
  codex: on
```

A switch covers its agent everywhere, the cloud computer and the Mac alike
(`config_coding_agents.users_coding_agents_on`). This is a legal rule, so it lives in code and config, not in
the prompt. While one is off:

- The model never sees it. `CodingAgent`'s description and parameters, and the Code changes section
  of the chat's and background runs' prompts, are built from the switches. A switch is part of the
  prompt version, so a chat made before it is built again and re-pins its tools at its next turn. With
  both off, `choose`, `models`, `sign_in`, `model` and `default` aren't offered, and the prompt says
  the user's own Claude Code and Codex aren't available in Atlas yet.
- Every action that would start, sign in or choose it is refused in code
  (`coding_agent_choice.switched_off`): a launch naming it, a follow-up to one of its jobs, `choose`,
  `models` and Codex's `sign_in`. The refusal is in words the model can tell the user: theirs isn't
  available in Atlas yet, and Atlas's coding agent can do the job.
- A default the user chose while it was on goes to Atlas's coding agent until it is on again. The
  stored choice stays.
- Its jobs are kept. Reading them (get, list, dump) and stopping them still work.

The engine is the only door. The cloud computer's service starts a job only when the engine asks
(`/coding/start`), and so does the desktop (`coding.start`, asked only by `coding_on_the_mac`).
The desktop shows no picker of coding agents. So neither has a switch of its own.

Reading the user's Claude Code and Codex setup on their Mac (`FetchConnectedActivity`, after its
card) stays on. It runs neither program and Grok Bot does it too
(`docs/adr/2026-11-12-atlas-reads-the-users-coding-tool-setup-after-its-card.md`).

## Considered options

- **Leave them on and tell the model not to offer them.** Rejected: a prompt rule can be talked
  round, and only money and legal rules belong in code. This one is legal.
- **Remove the user's own coding agents from the code until the OK.** Rejected: the drivers, the
  sandbox and their tests are built and checked; a switch keeps them working for the day the OK
  comes, and turning one on is a config change.
- **One switch for both.** Rejected: the two vendors' terms differ and may be cleared at
  different times.
