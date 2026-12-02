# Complete-chat initiative comparisons

Run from the dev checkout with its installed environment and an OpenAI key supplied privately:

```sh
.venv/bin/python evals/chat_initiative.py --source /path/to/checkout --case jobs --label candidate --output evals/chat-initiative/results/candidate.json
```

Cases: `jobs` (unreadable attachment plus readable career summary), `jobs-readable` (readable CV and wrong-person newer Drive file), `jobs-delegated` (two explicitly requested bounded subagents), and `vc` (finite benchmark evidence with deliberately fictional firms). A real model drives real tool handlers and task lifecycle; Google and research transports are synthetic. The finite catalogue is returned equally for every search, so it tests evidence reuse and stopping rather than search relevance. Preserve this limitation when interpreting results. Case data and all posting requirements are invented, including roles shown under public employer names; do not use them as job recommendations.

`--public-web --case vc` uses actual Tavily research instead of the finite catalogue; supply its key privately. `--source` selects the full engine checkout, not just its prompt. Comparisons use the same model and reasoning configuration. Private account data, credentials and profile traces are excluded. Run each process under a wall timeout as well as its call/cost limits. `results/` retains unsuccessful iterations to avoid hiding failures; see `.scratch/chat-initiative/verification.md` for the interpreted evidence.

Result JSON files contain readable metrics and actual replies. Their full event/history payloads are retained losslessly under `results/traces/*.json.gz` to keep the review diff small.
