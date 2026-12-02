# compose-reads-connection

**The question:** with a page of an app the user connected on screen, does a Compose press read
the figure through that connection rather than off the picture?

A dashboard rounds ("$4.2K") and a picture cuts off; the connection holds the record. Grok Bot puts
the connector first and the screen last ("prefer pulling the data through it ... over reading
charts or tables off the screen, which you are unreliable at",
`~/code/atlas-studies/grokbot/TOOL-ORDER.md:36-37`). The press names the connected app on screen
beside its screen line (`atlas.compose.compose.connected_app`,
`docs/adr/2026-11-18-a-press-reads-the-connected-app-on-screen.md`). This eval checks that the
model acts on it.

**Run it** from the repo root, with each model's key set (DEEPSEEK_API_KEY for the production
deepseek-flash, OPENAI_API_KEY for gpt-5.6-luna; every press is a billed call):

```sh
PYTHONPATH=. uv run python evals/compose-reads-connection/run.py            # production + gpt-5.6-luna
PYTHONPATH=. uv run python evals/compose-reads-connection/run.py --model deepseek-flash
```

- **Fixtures:** `cases.json` (the screen, the user's words, the app and the exact figure),
  `run.py`'s seeds (HubSpot's deal board with Acme's deal at 4,213 USD;
  Stripe with Acme's open invoice of 4,213.50 USD, connected by key and switched on), and
  `pictures/`, which show each figure only rounded (drawn by `make_pictures.py`; run it again after
  changing one). Each case runs on a fresh profile with its app connected on the tests' fake
  (`App` in `../engine.py`).
- **Scorer:** `connection_verdict` in `../scoring.py`. A case passes when the run read the app's
  connection at least once and the read answered (`RunAppAction` for HubSpot, an action that only
  reads; `RunFinanceRead` for Stripe; with that app, finished without an error in the run's
  record), and the answer carries the exact figure by value: "$4,213.5" is 4,213.50, while
  "$4,213,000" is not 4,213. An answer from the picture alone fails.
- **Results:** `results/<date>-<model>.json`, committed, one per model per run. None yet: the first
  keyed run is pending.
- **Offline check:** `tests/evals/test_compose_reads_connection.py` drives both cases through the
  engine on the fake OpenAI (no key), so the seeds, the connection and the screen line stay
  working.
- **Limit:** one case per app, and Amplitude, the third app the row names, waits on its real hosts
  and provider id.
