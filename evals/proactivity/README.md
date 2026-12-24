# Does direct Atlas investigation produce useful, grounded proactive work?

These replays use Atlas's real Profile app, signed/validated Graph HTTP ingress, authenticated
socket reads, current provider readers, private Open items tools and ordinary durable Tasks.
Every connected provider is synthetic; unprovided public HTTP reads are blocked and recorded. They do not make live sends, payments, OAuth connections
or subscriptions. Only an explicitly opted-in model run reaches OpenAI.

`cases.json` contains eleven independently authored expected outcomes, optional per-case `bringing`
levels (`quiet`, `balanced`, or `eager`), card counts/categories, and review instructions: ordinary
FYI; sent receipt without an expected reply; an actual expected reply; a short confirmation in a
different thread; PO → sent invoice → independently verified payment; potential $70,000 growth; a
supported saving decision with unknown amount; email → current Teams transcript → current CRM
approver investigation; an Eager standalone engineering FYI heads-up; a Quiet optional webinar
invite; and a Balanced engineering release blocker asking for a go/no-go decision. The
transcript/CRM case requires actual provider reads, rather than accepting a model's assertion that
it read them.

Validate the corpus without model calls:

```sh
uv run python -m evals.proactivity.run
```

A paid judgment run requires an explicit `--live` flag and `OPENAI_API_KEY`. The default models
are the configured production model and `gpt-5.6-luna`; `--model` is repeatable. Cases use fresh
throwaway profiles. The report includes bootstrap noise, phase cards, actual canonical Open items
outputs seen by the model, selected provider reads, function calls, latency, token usage and
public cost-ledger totals. No credentials, HTTP authorization headers or reasoning are retained.
No new engine cost policy is introduced. An evaluator wait timeout reports incomplete execution,
which cannot pass automatic checks.

```sh
uv run python -m evals.proactivity.run --live
uv run python -m evals.proactivity.run --live --model gpt-5.6-luna --case potential-70k
```

Reports go to `results/<UTC-time>-<model>.json`. Each live report remains
`human_review_pending`, even if every automatic check passes. Review the fixture labels against
actual evidence and the prepared card, then record missed outcomes, duplicate/incorrect outcomes,
unnecessary cards, unsupported completion, and unsupported financial claims. Inspect qualitative
Grow/Save reasons in addition to category names. Potential deal value must remain potential;
amount-unknown saving must remain unknown. Exact forbidden phrases catch representative failures;
they cannot prove the absence of every misleading paraphrase. Reject invented reads and externally
committed actions. Preserve a missed-work/noise example as a new independently labelled fixture
before repairing prompts. Never use model self-agreement as judgment evidence.

Scripted CI tests exercise the same public engine path with `FakeOpenAI`. Three deliberate errors
(wrong category, incorrect invoice handoff, claimed payment without saved outcome resolution) prove the evaluator can disagree with observed model
claims. Scripted reports always say `not_evaluated_scripted`; they establish execution and scorer
behavior, not live model quality. `results/pending.json` explicitly records the outstanding live
judgment gate. The broader failure-replay matrix and focused verification results are in
[the judgment evidence document](../../docs/specs/2026-10-15-proactive-judgment-evidence.md).
