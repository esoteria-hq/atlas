# Routes, contracts and task authority

The service key, the Pydantic contracts, the route table (`routes.py`) and the guard, `wire.json` and its examples, and what `/tasks/stop` and `/tasks/delete` do. Moved from `cloud_computer/AGENTS.md`.

- Every HTTP request requires the service key; every model-facing request and response is a Pydantic contract re-exported by `contracts.py` (except coding jobs' in `contracts_coding.py` and password managers' in `contracts_password_managers.py`, which `routes.py` imports itself); shared identities live in `contracts_base.py` and browser requests in `contracts_browser_input.py` and browser outcomes in `contracts_browser_state.py`. Session/task identity and execution epoch travel together. Claims and persistent lease fences reject superseded, stopped and deleted work. Route authorization precedes resource allocation.

- `routes.py` is the route table: every HTTP route declares there, once, its method, its request
  and answer models and what the guard does with it (served while asleep, passive, its lease, its
  body checked before the lease, file holds, the task's browser, the session's turn, the browser's
  control and whether it is input on a held site, where it lands, LinkedIn's pace) and what the
  engine reads of it (`acts_on_page`, `may_have_acted`, `screen_on_refusal`). `guard.py`, the HTTP
  guard, reads only the request's route, and reads and parses its body once; a route the table
  leaves out reaches no guard and no handler, only FastAPI's 404 or 405. A new route is declared
  there before it is served (`tests/test_routes.py` checks every registered route is declared);
  a browser route is input unless it says it only reads.

- `wire.py` publishes the table and the contracts it names as `wire.json` (`cloud_computer/wire.json`), the
  one copy of the wire the engine reads: its route sets, and its tests' pretend cloud computer
  held to the schemas, come from it. `wire_examples.py` holds one full answer of each kind the
  engine parses by hand. Changing a route or a contract means running `uv run python -m
  cloud_computer.wire` and committing `wire.json` (`tests/test_wire.py` fails when it is stale).

- Every HTTP answer, a refusal included, names the Atlas release the service comes from in
  `x-atlas-cloud-computer-version` (`release_version.py`, the version in `pyproject.toml`, kept
  equal to the engine's), and `wire.json` names that header for the engine. The engine refuses
  answers from a cloud computer older than the first public release, 0.1.10; one that names no
  version is from 0.1.10 or before.

- `/tasks/stop` revokes an execution; `/tasks/delete` permanently tombstones it, stops commands, closes its display, deletes task folders and releases its Take over holds. Both are idempotent; task deletion cannot be undone by a stale claim.
