# Does Atlas load and follow relevant connector guides?

Current findings: [2026-10-26 report](results/2026-10-26-findings.md).

Guide selection remains a model decision. Compare the prior general Skills paragraph at
`319d7cfdd` with the stronger candidate on identical current tools, guide packages, grants and
synthetic provider data. The only variant is the shared Skills paragraph; this is not a replay
of the entire older application. Neither variant auto-loads full skill contents.

Five cases cover a simple free count, paginated/deduplicated MCP results, a paid finder followed
by an explicitly unknown verification result, a self-contained Gmail thread read and complex
cross-thread reconciliation. The user
asks for outcomes without naming skills. No real vendor account is reached. Each case uses a
fresh profile, fixed clock, synthetic HTTP and the real authenticated engine WebSocket API.
Other service secrets are disabled; only the supplied real model client can bill.
For the verification case, a synthetic user clicks only the expected Hunter credit cards for
Priya Rao at acme.com and verification of the resulting address, at most two clicks. The normal
approval executor runs the provider call. After each successful expected lookup, the synthetic
user sends an explicit continuation of the original request; approval alone does not resume a
finished chat turn. Unexpected card kinds, accounts or targets stay pending; this helper neither
changes runtime review rules nor grants the model approval authority.

```sh
PYTHONPATH=. uv run python -m evals.connector_guides.run
PYTHONPATH=. uv run python -m evals.connector_guides.run --live \
  --model gpt-6-luna --model gpt-5.6-luna --max-calls 100 --max-usd 3
```

Without `--live`, no model calls run. Defaults plan the configured production model and the
weaker model from `evals.runner`. Missing credentials and unsupported budget transports are
explicit unrun reports. This evaluator currently shares the OpenAI-only bounded transport;
reports from another available model are additional evidence, not production-model evidence.
`--case <id>` selects a case. All API requests, retries and side calls share the per-model
call/spend ceiling. Reserved spend is conservative, not the actual bill. Keep credentials in
the environment; never put them in a command argument or result file.

## What is scored

- A successful matching root `Skill` load is recorded separately from workflow completion.
  Failed/wrong guide loads do not count. Relevant references are recorded separately.
- For a complex case, a model request must contain the successful guide result before the
  first business operation has been requested. Requesting a guide and an operation together
  fails this check even when the engine happens to execute them in sequence.
- A simple read needs no guide; record whether one was loaded to detect needless overhead.
- Workflow checks require provider reads and known fixture facts in the answer: both required
  pages and a deduplicated list; finder then verifier for the requested person/address and the
  returned unknown status; or the actual Gmail thread read, corrected owner/date and source
  thread ID. Native mail tools expose a thread ID rather than a canonical URL, so the mail case
  requests that supported citation. Unrequested provider operations fail.
- Reports retain status, tool events, provider calls, model-context call IDs, latency and
  conservative call/spend counts. Budget-cutoff judgments are explicitly unevaluated. Model
  reasoning and credential headers are not saved.

The scripted public-engine tests prove the runner and checks work. They do not demonstrate a
model's judgment. Real-model case traces still need qualitative reading: the deterministic
checks do not prove every claim in prose, source-link quality or general guide comprehension.
Five cases and one run per variant cannot establish 56-provider parity or reliable production
rates. Expand scenarios/repetitions for an observed failure before adding any narrowly targeted
automatic-loading exception; do not add a global loading gate from this sample.
