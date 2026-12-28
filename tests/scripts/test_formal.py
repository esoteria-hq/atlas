"""scripts/formal.py holds the code a formal model describes to that model, and each model's
breaks to its current text."""

import hashlib
import io
import json
import platform
import subprocess
import sys
import tarfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from formal_covers import check_covers, covered_source, digest, stale

import formal
from formal import (
    MODELS,
    Download,
    breaks,
    broken,
    cfg_properties,
    model_file,
    theorem_at,
    with_only_property,
    without_properties,
)
from tests.waits import HANG_GUARD

DESK = """class Desk:
    def settle(self) -> int:
        return 1

    def other(self) -> int:
        return 2


def press() -> int:
    return 3
"""


def _repo(tmp_path: Path, text: str = DESK) -> Path:
    (tmp_path / "desk.py").write_text(text)
    return tmp_path


def test_a_covered_method_function_or_file_is_read_whole(tmp_path: Path) -> None:
    root = _repo(tmp_path)

    assert covered_source(root, "desk.py", "Desk.settle").startswith("def settle(self)")
    assert covered_source(root, "desk.py", "press") == "def press() -> int:\n    return 3"
    assert covered_source(root, "desk.py", "*") == DESK


CLIENT = """export class Client {
  private follow(id: string): void {
    if (id) {
      this.seen = 1;
    }
  }

  async replay(): Promise<void> {
    return;
  }
}
"""


def test_a_covered_typescript_method_is_read_to_its_closing_brace(tmp_path: Path) -> None:
    (tmp_path / "client.ts").write_text(CLIENT)

    follow = covered_source(tmp_path, "client.ts", "Client.follow")
    assert follow.startswith("  private follow(id: string)")
    assert follow.endswith("    }\n  }")
    assert covered_source(tmp_path, "client.ts", "Client.replay").startswith("  async replay()")
    with pytest.raises(LookupError):
        covered_source(tmp_path, "client.ts", "Client.missing")


def test_a_change_to_covered_code_is_stale_and_one_beside_it_is_not(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    covers = {"desk.py": {"Desk.settle": digest(covered_source(root, "desk.py", "Desk.settle"))}}

    _repo(tmp_path, DESK.replace("return 2", "return 20"))
    assert stale(root, covers) == []

    _repo(tmp_path, DESK.replace("return 1", "return 10"))
    assert stale(root, covers) == ["desk.py Desk.settle"]


def test_covered_code_that_moved_away_is_stale(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    covers = {"desk.py": {"Desk.settle": digest(covered_source(root, "desk.py", "Desk.settle"))}}

    _repo(tmp_path, DESK.replace("def settle", "def settled"))

    assert stale(root, covers) == ["desk.py Desk.settle"]


def test_a_break_whose_text_is_not_there_exactly_once_is_refused() -> None:
    with pytest.raises(ValueError, match="0 times"):
        broken("A == 1", [("B == 2", "B == 3")])
    with pytest.raises(ValueError, match="2 times"):
        broken("A == 1 /\\ A == 1", [("A == 1", "A == 2")])


LEAN = """def kept : Bool := true

/-- A doc line. -/
theorem first (h : kept = true) : True := by
  trivial

theorem second : True := by
  trivial

def after : Nat := 1
"""


def test_a_lean_error_is_placed_in_the_theorem_whose_proof_holds_it() -> None:
    assert theorem_at(LEAN, 5) == "first"
    assert theorem_at(LEAN, 8) == "second"
    assert theorem_at(LEAN, 1) == ""
    assert theorem_at(LEAN, 10) == ""


FOLDERS = sorted(
    {path.parent for pattern in ("*/*.tla", "*/*.lean") for path in MODELS.glob(pattern)}
)


@pytest.mark.parametrize("folder", FOLDERS, ids=[folder.name for folder in FOLDERS])
def test_every_models_breaks_apply_to_its_text(folder: Path) -> None:
    model = model_file(folder).read_text()
    for each in breaks(folder):
        assert broken(model, each.edits) != model, each.name
        assert each.fails in model, f"{each.name}: {each.fails} is no property of the model"


def test_parallel_check_reports_a_failure_after_running_every_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    import formal

    seen: list[str] = []
    for name in ("broken", "healthy"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "Model.tla").touch()
        (folder / "breaks.json").write_text("[]")

    def check(folder: Path, *, processors: int | None = None) -> bool:
        seen.append(folder.name)
        return folder.name == "healthy"

    monkeypatch.setattr(formal, "MODELS", tmp_path)
    monkeypatch.setattr(formal, "check_model", check)
    monkeypatch.setattr(formal, "install", lambda: None)
    monkeypatch.setattr(sys, "argv", ["formal.py", "check", "--jobs", "2"])

    assert formal.main() == 1
    assert sorted(seen) == ["broken", "healthy"]


def test_formal_shards_cover_every_model_once_and_isolate_lean_and_heavy_tla() -> None:
    shards = [formal.shard_models(FOLDERS, f"{i}/4") for i in range(1, 5)]
    assigned = [folder for part in shards for folder in part]

    assert sorted(assigned) == FOLDERS
    assert len(assigned) == len(set(assigned))
    assert all(model_file(folder).suffix == ".tla" for part in shards[:3] for folder in part)
    assert all(model_file(folder).suffix == ".lean" for folder in shards[3])
    assert [folder.name for folder in shards[0]] == ["card_group_press"]
    assert [folder.name for folder in shards[1]] == ["wake_ups"]


def test_default_jobs_divides_processors_across_concurrent_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    import formal

    seen_processors: list[int | None] = []
    for name in ("first", "second"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "Model.tla").touch()
        (folder / "breaks.json").write_text("[]")

    def check(folder: Path, *, processors: int | None = None) -> bool:
        seen_processors.append(processors)
        return True

    def eight_cores(_pid: int) -> set[int]:
        return set(range(8))

    monkeypatch.setattr(formal, "MODELS", tmp_path)
    monkeypatch.setattr(formal, "check_model", check)
    monkeypatch.setattr(formal, "install", lambda: None)
    monkeypatch.setattr(formal.os, "sched_getaffinity", eight_cores, raising=False)
    monkeypatch.delenv("ATLAS_FORMAL_JOBS", raising=False)
    monkeypatch.setenv("CI", "true")
    monkeypatch.setattr(sys, "argv", ["formal.py", "check"])

    assert formal.main() == 0
    assert seen_processors == [4, 4]


def test_run_tlc_caps_jvm_heap_and_matches_workers_to_processors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "No error has been found\n", "")

    monkeypatch.setattr(formal, "install", lambda: (Path("/usr/bin/java"), Path("/tmp/tlc.jar")))
    monkeypatch.setattr(formal.subprocess, "run", fake_run)

    result = formal.run_tlc(tmp_path, "Spec", workers="auto", processors=3, max_heap="1g")

    assert result.passed
    assert "-Xmx1g" in captured[0]
    assert "-XX:ActiveProcessorCount=3" in captured[0]
    workers_index = captured[0].index("-workers")
    assert captured[0][workers_index + 1] == "3"


def test_default_jobs_caps_local_runs_unless_ci_or_env_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("ATLAS_FORMAL_JOBS", raising=False)
    assert formal.default_jobs(32, None) == formal.LOCAL_MAX_JOBS

    monkeypatch.setenv("ATLAS_FORMAL_JOBS", "6")
    assert formal.default_jobs(32, None) == 6

    monkeypatch.delenv("ATLAS_FORMAL_JOBS", raising=False)
    monkeypatch.setenv("CI", "true")
    assert formal.default_jobs(12, None) == 12


def test_a_stale_model_names_its_own_skill(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    record = tmp_path / "formal" / "desk_press" / "covers.json"
    record.parent.mkdir(parents=True)
    covers = {"desk.py": {"Desk.settle": digest(covered_source(root, "desk.py", "Desk.settle"))}}
    record.write_text(json.dumps({"sync": "0" * 40, "skill": "formal-desk", "covers": covers}))
    _repo(tmp_path, DESK.replace("return 1", "return 10"))

    assert not check_covers(root, update=False)
    assert "/formal-desk" in capsys.readouterr().out


@pytest.mark.parametrize("record", sorted(Path("formal").glob("*/covers.json")), ids=str)
def test_every_model_names_a_skill_that_exists(record: Path) -> None:
    skill = json.loads(record.read_text()).get("skill")
    assert skill, f'{record}: add "skill": the .claude/skills folder that checks this model'
    assert Path(".claude/skills", skill, "SKILL.md").is_file(), f"{record}: no skill {skill}"


def test_cfg_properties_and_single_property_isolation() -> None:
    cfg = (
        "SPECIFICATION Spec\n"
        "INVARIANTS\n"
        "    TypeOK\n"
        "PROPERTIES\n"
        "    FirstLive\n"
        "    SecondLive \\* comment\n"
        "CHECK_DEADLOCK FALSE\n"
    )
    assert cfg_properties(cfg) == ["FirstLive", "SecondLive"]
    isolated = with_only_property(cfg, "SecondLive")
    assert cfg_properties(isolated) == ["SecondLive"]
    assert "TypeOK" in isolated
    assert "CHECK_DEADLOCK FALSE" in isolated
    safety_only = without_properties(cfg)
    assert cfg_properties(safety_only) == []
    assert "TypeOK" in safety_only
    assert "CHECK_DEADLOCK FALSE" in safety_only


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _make_fake_jre_archive(dest: Path, *, java_bytes: bytes, modules_bytes: bytes) -> Download:
    archive = dest / "fake-jre.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for member_name, payload, mode in (
            ("jdk-test/bin/java", java_bytes, 0o755),
            ("jdk-test/lib/modules", modules_bytes, 0o644),
        ):
            info = tarfile.TarInfo(member_name)
            info.size = len(payload)
            info.mode = mode
            tar.addfile(info, io.BytesIO(payload))
    return Download(archive.as_uri(), _sha256(archive.read_bytes()))


def _make_fake_jar(dest: Path, *, jar_bytes: bytes) -> Download:
    jar = dest / "tla2tools.jar"
    jar.write_bytes(jar_bytes)
    return Download(jar.as_uri(), _sha256(jar_bytes))


def test_parallel_install_fetches_and_unpacks_once_across_threads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    java_bytes = b"#!/bin/sh\necho fake-java\n"
    modules_bytes = b"CAFEBABE" * 16_384
    jar_bytes = b"PK\x03\x04fake-tlc-jar"
    jre_download = _make_fake_jre_archive(
        tmp_path, java_bytes=java_bytes, modules_bytes=modules_bytes
    )
    jar_download = _make_fake_jar(tmp_path, jar_bytes=jar_bytes)

    cache_dir = tmp_path / "cache"
    key = (platform.system(), platform.machine())
    monkeypatch.setattr(formal, "CACHE", cache_dir)
    monkeypatch.setattr(formal, "JAVA", {key: jre_download})
    monkeypatch.setattr(formal, "TLC", jar_download)

    real_urlopen = formal.urllib.request.urlopen
    real_extractall = tarfile.TarFile.extractall
    count_lock = threading.Lock()
    fetch_counts: dict[str, int] = {}
    unpack_count = 0
    unpack_entered = threading.Event()
    release_unpack = threading.Event()

    def tracked_urlopen(url: str, *args: Any, **kwargs: Any) -> Any:
        with count_lock:
            fetch_counts[url] = fetch_counts.get(url, 0) + 1
        return real_urlopen(url, *args, **kwargs)

    def tracked_extractall(
        self: tarfile.TarFile, path: str | Path = ".", *args: Any, **kwargs: Any
    ) -> None:
        nonlocal unpack_count
        with count_lock:
            unpack_count += 1
        unpack_entered.set()
        release_unpack.wait(timeout=HANG_GUARD)
        real_extractall(self, path, *args, **kwargs)

    monkeypatch.setattr(formal.urllib.request, "urlopen", tracked_urlopen)
    monkeypatch.setattr(tarfile.TarFile, "extractall", tracked_extractall)

    with ThreadPoolExecutor(max_workers=4) as pool:
        first = pool.submit(formal.install)
        assert unpack_entered.wait(timeout=HANG_GUARD), "first worker never entered unpack"
        contenders = [pool.submit(formal.install) for _ in range(3)]
        time.sleep(0.05)
        release_unpack.set()
        results = [first.result(), *(future.result() for future in contenders)]

    expected_java = cache_dir / jre_download.sha256 / "jre" / "jdk-test" / "bin" / "java"
    expected_jar = cache_dir / jar_download.sha256 / "tla2tools.jar"
    assert results == [(expected_java, expected_jar)] * 4
    assert expected_java.read_bytes() == java_bytes
    assert (
        cache_dir / jre_download.sha256 / "jre" / "jdk-test" / "lib" / "modules"
    ).read_bytes() == modules_bytes
    assert expected_jar.read_bytes() == jar_bytes
    assert fetch_counts == {jre_download.url: 1, jar_download.url: 1}
    assert unpack_count == 1
    assert not list(cache_dir.rglob("*.partial"))
    assert not list(cache_dir.rglob("*.tmp"))


def test_parallel_install_succeeds_across_concurrent_processes(tmp_path: Path) -> None:
    java_bytes = b"#!/bin/sh\necho fake-java\n"
    modules_bytes = b"MOD-DATA" * 32_768
    jar_bytes = b"PK\x03\x04fake-tlc-jar-bytes"
    jre_download = _make_fake_jre_archive(
        tmp_path, java_bytes=java_bytes, modules_bytes=modules_bytes
    )
    jar_download = _make_fake_jar(tmp_path, jar_bytes=jar_bytes)
    cache_dir = tmp_path / "cache"
    go_flag = tmp_path / "go"

    worker_code = """
import hashlib, json, platform, sys, tarfile, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import formal

cache_dir = Path(sys.argv[2])
go_flag = Path(sys.argv[3])
jre_url, jre_sha = sys.argv[4], sys.argv[5]
jar_url, jar_sha = sys.argv[6], sys.argv[7]
expected_modules_sha = sys.argv[8]
expected_jar_sha = sys.argv[9]

formal.CACHE = cache_dir
formal.JAVA = {(platform.system(), platform.machine()): formal.Download(jre_url, jre_sha)}
formal.TLC = formal.Download(jar_url, jar_sha)

fetches = {}
unpacks = 0
real_urlopen = formal.urllib.request.urlopen
real_extractall = tarfile.TarFile.extractall

def tracked_urlopen(url, *args, **kwargs):
    fetches[url] = fetches.get(url, 0) + 1
    time.sleep(0.03)
    return real_urlopen(url, *args, **kwargs)

def tracked_extractall(self, path=".", *args, **kwargs):
    global unpacks
    unpacks += 1
    real_extractall(self, path, *args, **kwargs)
    time.sleep(0.05)

formal.urllib.request.urlopen = tracked_urlopen
tarfile.TarFile.extractall = tracked_extractall

while not go_flag.exists():
    time.sleep(0.005)

java, jar = formal.install()
modules_path = java.parent.parent / "lib" / "modules"
assert java.is_file(), f"missing {java}"
assert hashlib.sha256(modules_path.read_bytes()).hexdigest() == expected_modules_sha
assert hashlib.sha256(jar.read_bytes()).hexdigest() == expected_jar_sha
print(json.dumps({"java": str(java), "jar": str(jar), "fetches": fetches, "unpacks": unpacks}))
"""
    scripts_dir = str(Path(formal.__file__).resolve().parent)
    args = [
        sys.executable,
        "-c",
        worker_code,
        scripts_dir,
        str(cache_dir),
        str(go_flag),
        jre_download.url,
        jre_download.sha256,
        jar_download.url,
        jar_download.sha256,
        _sha256(modules_bytes),
        _sha256(jar_bytes),
    ]
    procs = [
        subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for _ in range(4)
    ]
    time.sleep(0.1)
    go_flag.write_text("go")
    outputs: list[dict[str, Any]] = []
    errors: list[str] = []
    for proc in procs:
        stdout, stderr = proc.communicate(timeout=HANG_GUARD)
        if proc.returncode != 0:
            errors.append(f"rc={proc.returncode}: {stderr.strip()}")
        else:
            outputs.append(json.loads(stdout.strip().splitlines()[-1]))

    assert not errors, "concurrent workers failed:\n" + "\n".join(errors)
    expected_java = str(cache_dir / jre_download.sha256 / "jre" / "jdk-test" / "bin" / "java")
    expected_jar = str(cache_dir / jar_download.sha256 / "tla2tools.jar")
    assert [(o["java"], o["jar"]) for o in outputs] == [(expected_java, expected_jar)] * 4
    assert sum(o["unpacks"] for o in outputs) == 1
    assert sum(o["fetches"].get(jre_download.url, 0) for o in outputs) == 1
    assert sum(o["fetches"].get(jar_download.url, 0) for o in outputs) == 1
    assert not list(cache_dir.rglob("*.partial"))
    assert not list(cache_dir.rglob("*.tmp"))


def test_failed_unpack_or_bad_hash_never_exposes_partial_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    java_bytes = b"#!/bin/sh\necho fake-java\n"
    modules_bytes = b"MOD" * 1024
    jar_bytes = b"PK\x03\x04jar"
    jre_download = _make_fake_jre_archive(
        tmp_path, java_bytes=java_bytes, modules_bytes=modules_bytes
    )
    jar_download = _make_fake_jar(tmp_path, jar_bytes=jar_bytes)
    cache_dir = tmp_path / "cache"
    key = (platform.system(), platform.machine())

    monkeypatch.setattr(formal, "CACHE", cache_dir)
    monkeypatch.setattr(formal, "JAVA", {key: jre_download})
    monkeypatch.setattr(formal, "TLC", jar_download)

    def broken_extractall(
        _self: tarfile.TarFile, path: str | Path = ".", *_args: Any, **_kwargs: Any
    ) -> None:
        (Path(path) / "half-written").write_bytes(b"corrupt")
        raise RuntimeError("unpack interrupted")

    real_extractall = tarfile.TarFile.extractall
    monkeypatch.setattr(tarfile.TarFile, "extractall", broken_extractall)
    with pytest.raises(RuntimeError, match="unpack interrupted"):
        formal.install()

    jre_dir = cache_dir / jre_download.sha256 / "jre"
    assert not jre_dir.exists()
    assert not list(cache_dir.rglob("*.partial"))
    assert not list(cache_dir.rglob("*.tmp"))

    monkeypatch.setattr(tarfile.TarFile, "extractall", real_extractall)
    java, jar = formal.install()
    assert java.read_bytes() == java_bytes
    assert jar.read_bytes() == jar_bytes

    bad_jar = Download(jar_download.url, "0" * 64)
    monkeypatch.setattr(formal, "TLC", bad_jar)
    with pytest.raises(SystemExit, match="sha256"):
        formal.install()
    assert not (cache_dir / bad_jar.sha256 / "tla2tools.jar").exists()
    assert not list((cache_dir / bad_jar.sha256).glob("*.tmp"))
