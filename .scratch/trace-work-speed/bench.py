"""One measured run: a fresh copy of a seeded profile, the real engine (`atlas serve`) on it, the
probe (`probe.py`) asking it every 15 ms, an idle stretch, then the work, then a quiet stretch.

    uv run python .scratch/trace-work-speed/bench.py report <seeded home> <out dir>
    uv run python .scratch/trace-work-speed/bench.py copy <seeded home> <out dir>
    uv run python .scratch/trace-work-speed/bench.py control <seeded home> <out dir>

`report` posts Help's debug report for each seeded chat in turn (smallest first). `copy` serves
the fake Langfuse, switches the profile's copy on with `atlas langfuse set` and waits until every
seeded run's trace arrived. `control` does nothing for as long as a copy takes. With
BENCH_PYSPY=<file> the engine runs under `py-spy record --gil`, which samples only the thread
holding the GIL, so what holds up the event loop shows. Writes `probe.csv`, `phases.json` and `engine.log` to the out dir."""

import io
import json
import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import httpx

HERE = Path(__file__).parent
REPO = HERE.parent.parent
TOKEN = "dev"
IDLE = 10.0
QUIET = 5.0


def free_port() -> int:
    with socket.socket() as found:
        found.bind(("127.0.0.1", 0))
        return int(found.getsockname()[1])


def wait_until(check, seconds: float, what: str) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            if check():
                return
        except Exception:
            pass
        time.sleep(0.25)
    raise SystemExit(f"timed out waiting for {what}")


def run(case: str, seeded: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    home = out / "home"
    shutil.rmtree(home, ignore_errors=True)
    shutil.copytree(seeded, home)
    env = {**os.environ, "ATLAS_HOME": str(home)}
    for name in ("OPENAI_API_KEY", "DEEPSEEK_API_KEY", "MOONSHOT_API_KEY"):
        env.pop(name, None)
    uv = ["uv", "run", "--project", str(REPO)]
    subprocess.run([*uv, "atlas", "token", "set"], input=f"{TOKEN}\n", text=True, env=env,
                   check=True, capture_output=True)
    sessions = json.loads((seeded.parent / f"{seeded.name}.json").read_text())["sessions"]
    port = free_port()
    log = open(out / "engine.log", "w")
    # BENCH_PYSPY=<file>: the engine runs under py-spy, for a run whose numbers aren't reported.
    profiled = os.environ.get("BENCH_PYSPY")
    spy = ["uvx", "py-spy", "record", "--subprocesses", "--threads", "--gil", "--format",
           "speedscope", "--rate", "200", "-o", profiled, "--"] if profiled else []
    # BENCH_GC=1: the engine logs each full garbage collection to gc.csv.
    serve = ([*uv, "python", str(HERE / "gc_logged_serve.py"), str(out / "gc.csv")]
             if os.environ.get("BENCH_GC") else [*uv, "atlas"])
    engine = subprocess.Popen([*spy, *serve, "serve", "--port", str(port)], env=env, stdout=log,
                              stderr=subprocess.STDOUT, cwd=REPO, start_new_session=True)
    fake = None
    probe = None
    phases: dict[str, object] = {"case": case, "engine_pid": engine.pid, "port": port}
    try:
        base = f"http://127.0.0.1:{port}"
        headers = {"Authorization": f"Bearer {TOKEN}"}
        wait_until(lambda: httpx.get(f"{base}/health", headers=headers).status_code == 200, 300,
                   "the engine's /health")
        time.sleep(5)
        probe = subprocess.Popen([*uv, "python", str(HERE / "probe.py"), str(port), TOKEN,
                                  str(out / "probe.csv")], cwd=REPO, start_new_session=True)
        wait_until(lambda: (out / "probe.csv").stat().st_size > 200, 60, "the probe's first answers")
        time.sleep(1)
        windows: list[dict[str, object]] = []
        start = time.time()
        time.sleep(IDLE)
        windows.append({"phase": "idle", "start": start, "end": time.time()})
        if case == "report":
            for session_id, runs in sorted(sessions.items(), key=lambda item: item[1]):
                start = time.time()
                answer = httpx.post(f"{base}/client/debug-report", params={"session": session_id},
                                    headers=headers, timeout=1200)
                end = time.time()
                windows.append({"phase": f"report_{runs}", "start": start, "end": end,
                                **report_contents(answer, runs)})
                time.sleep(QUIET)
        elif case == "control":
            start = time.time()
            time.sleep(130)
            windows.append({"phase": "control", "start": start, "end": time.time()})
        else:
            fake_port = free_port()
            fake = subprocess.Popen([*uv, "python", str(HERE / "fake_langfuse_server.py"),
                                     str(fake_port)], cwd=REPO, start_new_session=True)
            stats_at = f"http://127.0.0.1:{fake_port}/_stats"
            wait_until(lambda: httpx.get(stats_at).status_code == 200, 60, "the fake Langfuse")
            expected = sum(sessions.values())
            start = time.time()
            subprocess.run([*uv, "atlas", "langfuse", "set", f"http://127.0.0.1:{fake_port}"],
                           input="pk-lf-test\nsk-lf-test\n", text=True, env=env, check=True,
                           capture_output=True)
            wait_until(lambda: httpx.get(stats_at).json()["traces"] >= expected
                       and waiting(home) == 0, 3600, "every run's trace at the fake")
            end = time.time()
            stats = httpx.get(stats_at).json()
            windows.append({"phase": f"copy_{expected}", "start": start, "end": end,
                            "expected_runs": expected, "outbox_left": waiting(home), **stats})
            start = time.time()
            time.sleep(QUIET)
            windows.append({"phase": "after", "start": start, "end": time.time()})
        phases["windows"] = windows
    finally:
        for process in (probe, fake, engine):
            if process is not None and process.poll() is None:
                os.killpg(process.pid, signal.SIGINT if process is engine and profiled
                          else signal.SIGTERM)
        for process in (probe, fake, engine):
            if process is not None:
                try:
                    process.wait(30)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
        log.close()
        (out / "phases.json").write_text(json.dumps(phases, indent=2))
        shutil.rmtree(home, ignore_errors=True)


def waiting(home: Path) -> int:
    with sqlite3.connect(f"file:{home / 'atlas.db'}?mode=ro", uri=True) as database:
        return database.execute("SELECT count(*) FROM trace_outbox").fetchone()[0]


def report_contents(answer: httpx.Response, runs: int) -> dict[str, object]:
    found: dict[str, object] = {"status": answer.status_code, "zip_bytes": len(answer.content),
                                "seeded_runs": runs}
    if answer.status_code != 200:
        found["error"] = answer.text[:300]
        return found
    with zipfile.ZipFile(io.BytesIO(answer.content)) as report:
        names = report.namelist()
        found["files"] = names
        found["readme"] = report.read("README.txt").decode()[:2000]
        if "trace.json" in names:
            found["runs_in_trace_json"] = len(json.loads(report.read("trace.json"))["runs"])
            found["trace_json_bytes"] = report.getinfo("trace.json").file_size
        if "trace.txt" in names:
            found["trace_txt_bytes"] = report.getinfo("trace.txt").file_size
    return found


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
