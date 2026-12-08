# Layers, the clock and dependencies

What `pyproject.toml` holds the engine to: the import layers, the clock rule (ruff's TID251) and dependency bounds. Moved from `atlas/AGENTS.md`, which keeps the rules every engine change needs. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

- Every top-level module of `atlas/` sits in one layer of the engine's layers contract, the first
  in `pyproject.toml` (`[tool.importlinter]`; the comment on each layer says what it holds), and
  imports only the layers below it. `lint-imports` (`scripts/check python-static`) fails an import
  that points up and a module in no layer; `tests/scripts/test_import_layers.py` names the layer
  a new module goes in (`docs/adr/2026-11-08-every-engine-module-sits-in-an-import-layer.md`).

- Engine code reads the time from the clock it is handed (`clock`, `now=`) and waits on it: ruff
  (TID251) refuses `time.time`, `time.sleep`, `asyncio.sleep`, `datetime.now` and `date.today`
  in `atlas/`. The clocks themselves, where the real time enters as a default a caller replaces,
  are exempt as whole files in `pyproject.toml`; every other real-clock read carries
  `# noqa: TID251 - <why>` on its line (a developer command, a wait paced by something outside,
  a Trace's times, an operator's date checked against the calendar), so RUF100 flags it once the
  read goes
  (`docs/adr/2026-11-09-renderer-and-engine-shape-rules.md`).

- The clocks ruff can't name are `scripts/check_clock_reads.py`'s (in `scripts/check
  python-static` and a push's plan): `time.monotonic`, `time.perf_counter` (and their `_ns`), an
  event loop's own clock (`loop.time()`, a name or attribute bound to `get_running_loop()`) and its
  timers (`call_later`, `call_at`). Work paced or scheduled by one of them can't be moved by a
  test, so a test sits it out in real time (the Rolodex mail read-back's Gmail quota, 22
  s). Such work reads the clock it is handed and waits on it; a read that paces nothing (a
  timeout, a measured duration, a log's timestamp, a cache's freshness, a retry's backoff after a
  failure, a keepalive a client times) says so with `# real clock: <why>` on its line or on a
  comment line just above it. An allowance that allows no read fails, so it goes with its read.
  There are no whole-file exemptions: a clock passed as a default (`clock=time.monotonic`) says
  why too.

- TID251 also refuses the standard library's XML parsers in `atlas/` (`xml.etree`'s, minidom's
  and `xml.sax`'s): the XML the engine reads is someone else's (an Office file, a feed), so it is
  parsed with `defusedxml`, a direct dependency, which refuses entities and DTDs.

- Dependencies carry upper bounds (`>=floor,<next_major`). Add them with `uv add`, then bound them.
