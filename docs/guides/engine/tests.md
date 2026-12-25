# Engine tests

How the engine's tests are laid out and run: the throwaway `ATLAS_HOME` and its migrated database, the scripted fake OpenAI and routed replies, Subagent reports, and waits that fail only on a hang. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

- Tests live in `tests/`, mirroring `atlas/` (`atlas/api/app.py` → `tests/api/test_app*.py`).
  They assert behaviour through a module's public interface: inputs in, observable results out.

- Every test runs against a throwaway `ATLAS_HOME` (`tests/suite_fixtures.py`), so code that
  reads `atlas.paths` is isolated for free. That home starts with a copy of a database migrated
  once per run, so `connect()` finds nothing left to apply; a test that builds or migrates the
  database itself from empty is marked `@pytest.mark.no_database`. `scripts/check` runs the
  tests in parallel, one process per core, each given its part of the files by their recorded
  times (`scripts/shard_parts.py`), so no test may rely on another's order or leftovers.
  `scripts/test.sh` runs files whose recorded times add up to six seconds or more in up to four
  processes (`scripts/test_workers.py`); `-n 1` keeps them in one, as `-s`, `--pdb`, `-k` and a
  single test do.
  `tests/conftest.py` imports no engine code, so xdist's controller (`-n`, run by hand), which
  runs no test, starts its workers at once; a fixture every test sees goes in
  `tests/suite_fixtures.py`.

- Model-facing tests use the scripted fake OpenAI (`tests/fakes/fake_openai.py`, fixture
  `fake_openai`), which records every request, and assert what was sent. Its scripting API is
  in the file's docstring. Engine tests drive `create_app(openai=fake_openai.client())` through
  FastAPI's `TestClient`; `tests/api/rpc.py` speaks the WebSocket JSON-RPC. The fixture treats
  the engine's side calls (`tests/fakes/side_calls.py`: titles, the memory upkeep, compression
  summaries) apart: they take only replies routed to them with `when=` and are recorded in
  `fake_openai.side_requests`, so a run's scripted replies and `fake_openai.requests` stay the
  run's own. An unrouted reply scripted while an engine runs first waits for every run already
  due to call the model (a card's chat carrying on, a request owed its Subagents' reports, a
  background command's news, a retry due, the Wake-up of an app's change still being read or
  admitted, a new connection's first review among them) to end, except one the test holds at a `Hold`
  (`tests/fakes/runs_due.py`), so a late run can't take the reply meant for the request the test
  makes next. A reply routed with `when=` waits for nothing, so a late run its route matches (a
  parent woken with its Subagents' reports, a chat, a round) can still take it: script a run's
  reply before what wakes it, or route it narrowly enough that only the request meant matches. Never
  script an unrouted reply inside a transaction of your own: the engine can't make the passes the
  wait needs. A Subagent's answer whose report the test waits for is held at a `Hold` released
  once Atlas's turn has ended: a Subagent that ends before Atlas's next call is told in that call,
  with no report turn. A test that waits for a report turn on a free answer fails even when the
  report came, saying how to hold it (`tests/fakes/report_turns.py`).

- A test waiting for the engine waits for what it needs, failing only on a hang: `until` and
  every wait helper give up after `HANG_GUARD` (`tests/waits.py`, two minutes), never a
  budget sized to the normal case, which a machine busy with parallel suites outruns. `until`
  fails naming its check (a lambda's source, or a function's name, with where it is), and a
  `Hold` nobody releases by then lets its work go on and fails the test's later `release`. A
  change can't add a local `until` or a deadline loop of its own beside it
  (`scripts/hand_rolled_waits.py`); older loops go as their lines change. A test that
  something doesn't happen asserts `quiet_for(seconds, check)` (true when nothing came; the fake
  Mac's `asks_nothing_for`), or counts a loop's `Passes`; where time is the subject it moves
  `MovableClock`. `fake_openai.late(seconds, when=)` makes a request arrive late, as load does.
  `tests/test_waits_fail_only_on_a_hang.py` fails a shorter deadline, timeout (`wait`, `join`,
  `wait_for`, `fail_after`, `settimeout`, `timeout=` on `get`, `result`, `acquire` and
  `subprocess.run`) or `range` loop that sleeps. It can't tell a bare `time.sleep` before an
  assert from a quiet window, so that one is on the writer. Since a failing wait lasts the guard,
  CI's engine tests stop after seven failures (`scripts/check`, `--maxfail`).
