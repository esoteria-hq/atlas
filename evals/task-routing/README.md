# Does Atlas choose the cheapest adequate capability?

Fifteen cases exercise loaded memory, authoritative Gmail over stale memory, current wiki knowledge, lightweight web
retrieval, missing capabilities, general delegation without a computer, a browser-only
portal, and how Atlas delegates: eight Subagents assigned in one turn, a quick question with
none, dependent steps chained across Subagent batches, Subagents' emails shown as cards
together, and the user's language carried into every assignment. Every case drives the authenticated public chat
API, with synthetic connections and pages, and follows each Subagent batch's message. The
scorer checks actual tool calls, facts, how many Subagents were assigned and when. Three
cases never mention Subagents: a Rolodex review of three accounts and a mail catch-up across
three should go to a Subagent within two of Atlas's own tool calls, a one-fact lookup to none.

Run from the repository root with an authorized OpenAI key:

```sh
PYTHONPATH=. uv run python evals/task-routing/run.py --model <production-model> --model <weaker-model>
```

`--case <name>` (repeatable) runs only the named cases, such as the six delegation cases.
`--limit <n>` runs only the first `n` selected cases and `--timeout <seconds>` bounds each case.

Each fresh profile limits the task family to $1, the profile to $2 and each run to 12 tool
iterations. These are estimated admission limits, not an invoice guarantee. The twelve-case runner
starts a fresh profile per case; a two-model run therefore admits at most $24 of task allowances,
plus bounded profile side calls. Model calls are real and billed; providers and computer are
synthetic. Browser correctness is covered separately by real Chrome/Linux conformance.

`results/pending.json` records that paid runs have not been authorized or performed. A scorer
pass on scripted tests establishes the evaluation plumbing, not real-model routing quality.
