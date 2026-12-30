import io
import json
import os
import sqlite3
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.api.app import create_app
from atlas.cli import main
from atlas.store import takes
from atlas.store.db import connect
from atlas.store.rolodex_pages import LOG, Change, ensure_folder, read, write
from tests.fakes.unix_server import short_dir
from tests.waits import HANG_GUARD


@pytest.fixture
def socket_dir() -> Iterator[Path]:
    with short_dir() as d:
        yield d


def test_token_set_makes_the_token_on_stdin_the_profiles_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("rep-token-9\n"))

    main(["token", "set"])

    client = TestClient(create_app())
    assert client.get("/health", headers={"Authorization": "Bearer rep-token-9"}).is_success


def test_setup_connects_the_desktop_on_this_computer_to_this_engine(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main(["setup"])

    said = capsys.readouterr().out
    assert "connects to http://127.0.0.1:8700" in said
    assert "--address" in said and "--host" in said, "another computer needs a reachable address"
    assert "earlier key is signed out when it next connects" in said, (
        "running it again signs out apps on the old key, but a socket already open keeps working"
    )

    client_file = paths.atlas_home() / "client.json"
    written = json.loads(client_file.read_text())
    assert written["server_url"] == "http://127.0.0.1:8700"
    assert written["self_hosted"] is True
    assert client_file.stat().st_mode & 0o777 == 0o600
    client = TestClient(create_app())
    assert client.get("/health", headers={"Authorization": f"Bearer {written['token']}"}).is_success


def test_setup_again_takes_the_old_token_back_and_keeps_another_address() -> None:
    main(["setup"])
    first = json.loads((paths.atlas_home() / "client.json").read_text())["token"]

    main(["setup", "--address", "http://mac-mini.local:8700/"])

    written = json.loads((paths.atlas_home() / "client.json").read_text())
    assert written["server_url"] == "http://mac-mini.local:8700"
    assert written["token"] != first
    client = TestClient(create_app())
    assert not client.get("/health", headers={"Authorization": f"Bearer {first}"}).is_success


@pytest.mark.parametrize(
    "address",
    [
        "mac-mini:8700",
        "ftp://mac-mini",
        "http://",
        "http:// bad host",
        "http://a b:8700",
        "http://127.0.0.1:abc",
        "http://127.0.0.1:99999",
    ],
)
def test_setup_refuses_an_address_that_isnt_a_web_address(address: str) -> None:
    main(["setup"])
    working = (paths.atlas_home() / "client.json").read_text()

    with pytest.raises(SystemExit):
        main(["setup", "--address", address])

    assert (paths.atlas_home() / "client.json").read_text() == working
    token = json.loads(working)["token"]
    client = TestClient(create_app())
    assert client.get("/health", headers={"Authorization": f"Bearer {token}"}).is_success


def test_setup_takes_a_web_address_whatever_its_scheme_case() -> None:
    main(["setup", "--address", "HTTP://Mac-Mini.local:8700"])

    written = json.loads((paths.atlas_home() / "client.json").read_text())
    assert written["server_url"] == "http://Mac-Mini.local:8700"


def test_token_set_refuses_an_empty_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n"))

    with pytest.raises(SystemExit) as refused:
        main(["token", "set"])

    assert refused.value.code != 0
    assert not paths.token_hash().exists()


def test_cloud_computer_set_gives_the_profile_its_cloud_computer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("# Dana's profile\ntimezone: America/New_York\n")
    monkeypatch.setattr(sys, "stdin", io.StringIO("machine-key-7\n"))

    main(["cloud-computer", "set", "http://10.0.1.23:8790"])

    assert config.cloud_computer_address() == "http://10.0.1.23:8790"
    assert paths.cloud_computer_key().read_text() == "machine-key-7"
    assert paths.cloud_computer_key().stat().st_mode & 0o777 == 0o600
    assert paths.config_file().read_text() == (
        "# Dana's profile\ntimezone: America/New_York\ncloud_computer: http://10.0.1.23:8790\n"
    )


def test_cloud_computer_set_again_replaces_the_address_and_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("first-key\n"))
    main(["cloud-computer", "set", "http://10.0.1.23:8790"])
    monkeypatch.setattr(sys, "stdin", io.StringIO("second-key\n"))

    main(["cloud-computer", "set", "http://10.0.1.40:8790"])

    assert paths.config_file().read_text() == "cloud_computer: http://10.0.1.40:8790\n"
    assert paths.cloud_computer_key().read_text() == "second-key"


def test_cloud_computer_set_refuses_what_isnt_an_address_or_a_missing_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("machine-key-7\n"))
    with pytest.raises(SystemExit):
        main(["cloud-computer", "set", "10.0.1.23"])
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n"))
    with pytest.raises(SystemExit):
        main(["cloud-computer", "set", "http://10.0.1.23:8790"])

    assert config.cloud_computer_address() is None
    assert not paths.cloud_computer_key().exists()


def test_migrate_brings_the_profiles_database_up_to_date() -> None:
    main(["migrate"])

    assert takes.recent(sqlite3.connect(paths.database())) == []


def test_atlas_migrate_creates_the_profile_database_in_wal_mode() -> None:
    main(["migrate"])

    with closing(sqlite3.connect(paths.database())) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)


def test_atlas_migrate_a_second_time_has_nothing_to_apply() -> None:
    main(["migrate"])
    with closing(sqlite3.connect(paths.database())) as db:
        applied = db.execute("SELECT name, applied_at FROM applied_migrations").fetchall()

    main(["migrate"])

    with closing(sqlite3.connect(paths.database())) as db:
        assert db.execute("SELECT name, applied_at FROM applied_migrations").fetchall() == applied


def test_atlas_migrate_prints_nothing_so_profilectl_json_stays_parseable(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main(["migrate"])

    assert capsys.readouterr().out == ""


def test_serve_on_a_unix_socket_answers_the_profiles_requests(
    isolated_home: Path, socket_dir: Path
) -> None:
    socket = socket_dir / "serve.sock"
    main(["migrate"])
    subprocess.run(
        [sys.executable, "-c", "from atlas.cli import main; main()", "token", "set"],
        input="rep-token\n",
        text=True,
        check=True,
        env={**os.environ, "ATLAS_HOME": str(isolated_home)},
    )
    skill = isolated_home / "bundled-skills" / "health-check" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text(
        "---\nname: health-check\ndescription: Check the profile's health\n---\n"
        "Read the profile's health endpoint.\n"
    )
    entrypoint = (
        "from atlas import paths; "
        "paths.bundled_skills_dir = lambda: paths.atlas_home() / 'bundled-skills'; "
        "from atlas.cli import main; main()"
    )
    log = socket_dir / "serve.stderr"
    with log.open("w") as stderr:
        server = subprocess.Popen(
            [sys.executable, "-c", entrypoint, "serve", "--uds", str(socket)],
            env={**os.environ, "ATLAS_HOME": str(isolated_home)},
            stderr=stderr,
        )
        try:
            with httpx.Client(transport=httpx.HTTPTransport(uds=str(socket))) as client:
                response = _get_when_listening(
                    server, client, "http://profile/health", "rep-token", log
                )
        finally:
            _stop_server(server)

    assert response.status_code == 200


def _get_when_listening(
    process: "subprocess.Popen[bytes]", client: httpx.Client, url: str, token: str, log: Path
) -> httpx.Response:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        try:
            return client.get(url, headers={"Authorization": f"Bearer {token}"})
        except httpx.TransportError as error:
            if process.poll() is not None or time.monotonic() > deadline:
                raise AssertionError(
                    f"CLI server did not answer {url} (exit: {process.poll()}).\n" + log.read_text()
                ) from error
            time.sleep(0.05)


def _stop_server(process: "subprocess.Popen[bytes]") -> None:
    if process.poll() is None:
        process.terminate()
    try:
        process.wait(timeout=HANG_GUARD)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def test_cache_reports_the_share_of_input_read_from_the_cache_least_cached_first(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from atlas.store.db import transaction
    from atlas.store.usage import Usage, record_usage

    now = time.time()
    with closing(connect()) as database, transaction(database):
        database.execute(
            "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
            " VALUES ('s-cold', 'chat', 'gpt-6-luna', 1.0, 1.0)"
        )
        record_usage(
            database,
            "s-cold",
            task="run",
            model="gpt-6-luna",
            usage=Usage(input_tokens=750, cached_tokens=250),
            now=now,
            call_id=None,
        )
        record_usage(
            database,
            "s-cold",
            task="run",
            model="gpt-6-luna",
            usage=Usage(input_tokens=200, cached_tokens=1_000),
            now=now,
            call_id=None,
        )
        record_usage(
            database,
            None,
            task="title",
            model="gpt-6-luna",
            usage=Usage(input_tokens=40),
            now=now,
            call_id=None,
        )

    main(["cache", "--days", "1"])

    assert capsys.readouterr().out.splitlines() == [
        "Cache over the last 1 day: 2,240 input tokens, 56% cached",
        "",
        "By task:",
        "  title                  1 calls        40 tokens    0% cached",
        "  run                    2 calls     2,200 tokens   57% cached",
        "",
        "Run calls, each session's first apart from the rest:",
        "  first                  1 calls     1,000 tokens   25% cached",
        "  later                  1 calls     1,200 tokens   83% cached",
        "",
        "Sessions, least cached first:",
        "  s-cold                                   2,200 tokens   57% cached",
    ]


def test_rolodex_accuracy_prints_what_lint_graded(capsys: pytest.CaptureFixture[str]) -> None:
    main(["rolodex", "accuracy"])
    assert capsys.readouterr().out == (
        "No claims checked yet: lint grades a sample after each reading.\n"
    )

    ensure_folder()
    log = read(LOG)
    assert log is not None
    write(
        [
            Change(
                LOG,
                log.text + "## [2026-10-23 21:30] lint | checked 4: 3 correct, 1 made up\n",
                log.version,
            )
        ],
        by="atlas",
        why="lint",
    )
    main(["rolodex", "accuracy"])

    assert capsys.readouterr().out == (
        "4 claims checked: 3 correct (75%), 0 out of date, 1 made up.\n"
    )


def test_smolvm_up_preserves_flags_passed_before_subcommand(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas import cloud_computer_smolvm

    seen: list[cloud_computer_smolvm.SmolvmOptions] = []
    rewound_ports: list[int | None] = []

    def fake_up(
        *,
        options: cloud_computer_smolvm.SmolvmOptions,
        say: object = None,
    ) -> str:
        seen.append(options)
        return f"http://127.0.0.1:{options.port}"

    def fake_rewind(checkpoint_name: str, *, port: int | None = None, say: object = None) -> str:
        rewound_ports.append(port)
        return f"http://127.0.0.1:{port or 18790}"

    monkeypatch.setattr(cloud_computer_smolvm, "run_in_smolvm", fake_up)
    monkeypatch.setattr(cloud_computer_smolvm, "smolvm_rewind", fake_rewind)

    main(
        [
            "cloud-computer",
            "smolvm",
            "--port",
            "19000",
            "--image",
            "custom",
            "--storage",
            "50",
            "up",
        ]
    )
    main(
        [
            "cloud-computer",
            "smolvm",
            "up",
            "--port",
            "19001",
            "--image",
            "other",
            "--storage",
            "60",
        ]
    )
    main(["cloud-computer", "smolvm", "up"])
    main(["cloud-computer", "smolvm", "rewind", "ckpt-1"])

    assert seen == [
        cloud_computer_smolvm.SmolvmOptions(port=19000, image="custom", storage_gb=50),
        cloud_computer_smolvm.SmolvmOptions(port=19001, image="other", storage_gb=60),
        cloud_computer_smolvm.SmolvmOptions(port=18790, image="debian:13-slim", storage_gb=30),
    ]
    assert rewound_ports == [None]
