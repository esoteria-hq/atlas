"""Tests for Atlas's self-hosted smolvm cloud computer (`atlas cloud-computer smolvm`)."""

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from atlas import cli, config, paths
from atlas.cloud_computer_smolvm import (
    NAME,
    SetupError,
    SmolvmOptions,
    run_in_smolvm,
    smolvm_checkpoint,
    smolvm_checkpoints,
    smolvm_logs,
    smolvm_pause,
    smolvm_remove,
    smolvm_resume,
    smolvm_rewind,
    smolvm_status,
    smolvm_stop,
    source_digest,
)


class FakeSmolvm:
    def __init__(
        self,
        *,
        exists: bool = False,
        running: bool = False,
        paused: bool = False,
        set_up: bool = False,
        host_port: int = 18790,
        port_taken: bool = False,
        supervisor_alive: bool = True,
        status_error: str | None = None,
    ) -> None:
        self.exists = exists
        self.running = running
        self.paused = paused
        self.host_port: int | None = host_port if exists else None
        self.image = "debian:13-slim"
        self.set_up_with = source_digest(paths.checkout()) if set_up else ""
        self.port_taken = port_taken
        self.supervisor_alive = supervisor_alive
        self.status_error = status_error
        self.key_hash: str | None = None
        self.calls: list[tuple[str, ...]] = []
        self.failing: str | None = None

    def __call__(self, argv: Sequence[str], stdin: bytes | None = None) -> str:
        call = tuple(argv)
        self.calls.append(call)
        if self.failing and self.failing in call:
            raise SetupError(f"smolvm {' '.join(call[:3])} failed")
        if call[:2] == ("machine", "status"):
            if self.status_error is not None:
                raise SetupError(self.status_error)
            if not self.exists:
                raise SetupError(
                    json.dumps({"error": {"code": "NOT_FOUND", "message": "machine not found"}})
                )
            state = "running" if self.running else "paused" if self.paused else "stopped"
            mappings = (
                [{"guest": 8790, "host": self.host_port, "protocol": "tcp"}]
                if self.host_port is not None
                else []
            )
            return json.dumps({"state": state, "port_mappings": mappings, "image": self.image})
        if call[:2] == ("machine", "create"):
            self.exists = True
            self.running = False
            self.paused = False
            if "-p" in call:
                spec = call[call.index("-p") + 1]
                self.host_port = int(spec.split(":")[0])
            if "--image" in call:
                self.image = call[call.index("--image") + 1]
            return "Created machine"
        if call[:2] == ("machine", "start"):
            if self.port_taken:
                raise SetupError("address already in use")
            self.running = True
            self.paused = False
            self.supervisor_alive = True
            return ""
        if call[:2] == ("machine", "stop"):
            self.running = False
            return ""
        if call[:2] == ("machine", "pause"):
            self.running = False
            self.paused = True
            return ""
        if call[:2] == ("machine", "resume"):
            self.running = True
            self.paused = False
            return ""
        if call[:2] == ("machine", "delete"):
            self.exists = False
            self.running = False
            self.paused = False
            self.host_port = None
            return ""
        if call[:2] == ("machine", "checkpoint"):
            output = Path(call[call.index("-o") + 1])
            output.mkdir(parents=True, exist_ok=True)
            (output / "manifest.json").write_text("{}", encoding="utf-8")
            return ""
        if call[:2] == ("machine", "exec"):
            cmd = call[call.index("--") + 1 :]
            if cmd == ("cat", "/etc/cloud-computer/self-hosted"):
                if not self.set_up_with:
                    raise SetupError("No such file or directory")
                return self.set_up_with
            if cmd == ("tee", "/etc/cloud-computer/self-hosted"):
                assert stdin is not None
                self.set_up_with = stdin.decode().strip()
                return ""
            if len(cmd) >= 3 and cmd[1] == "set-key-hash":
                self.key_hash = cmd[2]
                return ""
            if len(cmd) == 3 and cmd[0] == "/bin/sh" and "atlas-supervisor.pid" in cmd[2]:
                if not self.supervisor_alive:
                    raise SetupError("supervisor not running")
                return ""
            if cmd[:1] == ("tail",):
                return "[  0.300s] all 5 services launched"
            return ""
        return ""

    def did(self, *words: str) -> bool:
        return any(call[: len(words)] == words for call in self.calls)

    def installs(self) -> list[tuple[str, ...]]:
        return [call for call in self.calls if "install" in call]


def _answers(_address: str, _key: str) -> bool:
    return True


def _saved_key() -> str:
    return paths.cloud_computer_key().read_text()


def _engine_untouched() -> bool:
    return config.cloud_computer_address() is None and not paths.cloud_computer_key().exists()


def test_first_run_creates_provisions_and_connects_engine() -> None:
    smolvm = FakeSmolvm()

    address = run_in_smolvm(smolvm, answers=_answers)

    assert address == "http://127.0.0.1:18790"
    created = next(call for call in smolvm.calls if call[:2] == ("machine", "create"))
    assert "--block-private" in created
    assert "18790:8790" in created
    assert "30" in created
    assert any("/etc/cloud-computer/self-hosted" in arg for arg in created)
    started = next(call for call in smolvm.calls if call[:2] == ("machine", "start"))
    assert "--branchable" in started
    assert len(smolvm.installs()) == 1
    assert smolvm.set_up_with == source_digest(paths.checkout())
    assert config.cloud_computer_address() == address
    assert smolvm.key_hash == hashlib.sha256(_saved_key().encode()).hexdigest()


def test_stopped_machine_starts_and_reuses_provisioning() -> None:
    smolvm = FakeSmolvm(exists=True, running=False, set_up=True)

    run_in_smolvm(smolvm, answers=_answers)

    assert smolvm.did("machine", "start")
    assert not smolvm.did("machine", "create")
    assert smolvm.installs() == []
    assert smolvm.key_hash == hashlib.sha256(_saved_key().encode()).hexdigest()


def test_paused_machine_resumes_and_self_heals_if_supervisor_dead() -> None:
    smolvm = FakeSmolvm(exists=True, paused=True, set_up=True, supervisor_alive=False)

    run_in_smolvm(smolvm, answers=_answers)

    assert smolvm.did("machine", "resume")
    assert smolvm.did("machine", "stop")
    assert smolvm.did("machine", "start")
    assert smolvm.installs() == []


def test_running_again_rotates_key_only() -> None:
    smolvm = FakeSmolvm(exists=True, running=True, set_up=True)
    run_in_smolvm(smolvm, answers=_answers)
    first_key = _saved_key()

    run_in_smolvm(smolvm, answers=_answers)

    assert _saved_key() != first_key
    assert not smolvm.did("machine", "create")
    assert not smolvm.did("machine", "start")
    assert smolvm.installs() == []


def test_stale_checkout_reprovisions_and_restarts() -> None:
    smolvm = FakeSmolvm(exists=True, running=True, set_up=True)
    smolvm.set_up_with = "0" * 64

    run_in_smolvm(smolvm, answers=_answers)

    assert len(smolvm.installs()) == 1
    assert smolvm.did("machine", "stop")
    assert smolvm.did("machine", "start")
    assert smolvm.set_up_with == source_digest(paths.checkout())


def test_retry_after_incomplete_first_provision_does_not_race_stop() -> None:
    smolvm = FakeSmolvm(exists=True, running=True, set_up=False)

    run_in_smolvm(smolvm, answers=_answers)

    assert len(smolvm.installs()) == 1
    assert not smolvm.did("machine", "stop")
    assert smolvm.set_up_with == source_digest(paths.checkout())


def test_port_mismatch_on_existing_vm_is_refused() -> None:
    smolvm = FakeSmolvm(exists=True, running=True, set_up=True, host_port=18790)

    with pytest.raises(SetupError, match="Pass `--port 18790`"):
        run_in_smolvm(smolvm, options=SmolvmOptions(port=18801), answers=_answers)

    assert smolvm.key_hash is None
    assert _engine_untouched()


def test_taken_port_deletes_newly_created_vm() -> None:
    smolvm = FakeSmolvm(port_taken=True)

    with pytest.raises(SetupError, match="is that port in use"):
        run_in_smolvm(smolvm, answers=_answers)

    assert not smolvm.exists
    assert _engine_untouched()


def test_failed_provision_leaves_engine_untouched() -> None:
    smolvm = FakeSmolvm()
    smolvm.failing = "install"

    with pytest.raises(SetupError):
        run_in_smolvm(smolvm, answers=_answers)

    assert _engine_untouched()
    assert smolvm.set_up_with == ""


def test_unresponsive_service_mentions_logs_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("atlas.cloud_computer_smolvm.ANSWER_WAIT_S", 0)
    smolvm = FakeSmolvm(exists=True, running=True, set_up=True)

    with pytest.raises(SetupError, match="atlas cloud-computer smolvm logs"):
        run_in_smolvm(smolvm, answers=lambda _addr, _key: False)

    assert _engine_untouched()


def test_inspect_propagates_non_not_found_errors() -> None:
    smolvm = FakeSmolvm(
        status_error=json.dumps({"error": {"code": "IO_ERROR", "message": "corrupt db"}})
    )

    with pytest.raises(SetupError, match="corrupt db"):
        smolvm_status(smolvm)


@pytest.mark.parametrize(
    "options",
    [
        SmolvmOptions(port=0),
        SmolvmOptions(port=70000),
        SmolvmOptions(storage_gb=15),
        SmolvmOptions(image="   "),
    ],
)
def test_invalid_options_rejected_before_running_smolvm(options: SmolvmOptions) -> None:
    smolvm = FakeSmolvm()

    with pytest.raises(SetupError):
        run_in_smolvm(smolvm, options=options, answers=_answers)

    assert smolvm.calls == []
    assert _engine_untouched()


def test_checkpoint_list_duplicate_and_safe_rewind(monkeypatch: pytest.MonkeyPatch) -> None:
    smolvm = FakeSmolvm(exists=True, running=True, set_up=True, host_port=18805)
    assert smolvm_checkpoints() == []

    saved = smolvm_checkpoint("before-refactor", smolvm)
    assert saved.name == "before-refactor.checkpoint"
    assert saved.is_dir()
    assert smolvm_checkpoints() == ["before-refactor"]

    with pytest.raises(SetupError, match="already exists"):
        smolvm_checkpoint("before-refactor", smolvm)

    smolvm_checkpoint("before-refactor", smolvm, force=True)

    def port_busy(_port: int) -> bool:
        return False

    def port_open(_port: int) -> bool:
        return True

    monkeypatch.setattr("atlas.cloud_computer_smolvm._port_is_free", port_busy)
    with pytest.raises(SetupError, match="already in use"):
        smolvm_rewind("before-refactor", smolvm, port=18806, answers=_answers)
    assert smolvm.exists and smolvm.running

    monkeypatch.setattr("atlas.cloud_computer_smolvm._port_is_free", port_open)
    address = smolvm_rewind("before-refactor", smolvm, answers=_answers)
    assert address == "http://127.0.0.1:18805"
    created = next(call for call in smolvm.calls if call[:2] == ("machine", "create"))
    assert "--from" in created
    assert "--keep-identity" in created
    assert "--block-private" in created
    assert "18805:8790" in created
    assert config.cloud_computer_address() == address
    assert smolvm.key_hash == hashlib.sha256(_saved_key().encode()).hexdigest()


def test_invalid_or_missing_checkpoint_and_stopped_vm_refused() -> None:
    stopped = FakeSmolvm(exists=True, running=False, set_up=True)
    with pytest.raises(SetupError, match="must be running"):
        smolvm_checkpoint("snap1", stopped)

    with pytest.raises(SetupError, match="Invalid checkpoint name"):
        smolvm_checkpoint("../escape", stopped)

    with pytest.raises(SetupError, match="does not exist"):
        smolvm_rewind("nonexistent", stopped, answers=_answers)


def test_lifecycle_idempotency_logs_and_remove() -> None:
    smolvm = FakeSmolvm(exists=True, running=True, set_up=True)

    assert "all 5 services launched" in smolvm_logs(20, smolvm)
    assert smolvm_resume(smolvm) is False
    assert smolvm_pause(smolvm) is True
    assert smolvm_pause(smolvm) is False
    assert smolvm_resume(smolvm) is True
    assert smolvm_stop(smolvm) is True
    assert smolvm_stop(smolvm) is False

    with pytest.raises(SetupError, match="not paused"):
        smolvm_resume(smolvm)

    assert smolvm_remove(smolvm) is True
    assert smolvm_remove(smolvm) is False
    assert smolvm_status(smolvm) is None
    assert any(NAME in call and "delete" in call for call in smolvm.calls)


def test_running_vm_with_dead_supervisor_restarts_automatically() -> None:
    smolvm = FakeSmolvm(exists=True, running=True, set_up=True, supervisor_alive=False)

    address = run_in_smolvm(smolvm, answers=_answers)

    assert address == "http://127.0.0.1:18790"
    assert smolvm.did("machine", "stop")
    assert smolvm.did("machine", "start")
    assert smolvm.installs() == []


def test_status_stop_and_remove_without_state_dir_skip_download(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("ensure_smolvm must not be called without state dir")

    monkeypatch.setattr("atlas.smolvm_runtime.ensure_smolvm", boom)
    assert smolvm_status() is None
    assert smolvm_stop() is False
    assert smolvm_remove() is False
    assert smolvm_checkpoints() == []


def test_cli_dispatches_smolvm_commands(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[tuple[str, object]] = []

    def fake_up(*, options: SmolvmOptions, say: object = None) -> str:
        seen.append(("up", options))
        return f"http://127.0.0.1:{options.port}"

    def fake_checkpoint(name: str, *, force: bool = False, say: object = None) -> Path:
        seen.append(("checkpoint", (name, force)))
        return Path(f"/tmp/{name}.checkpoint")

    def fake_rewind(name: str, *, port: int | None = None, say: object = None) -> str:
        seen.append(("rewind", (name, port)))
        return f"http://127.0.0.1:{port or 18790}"

    def fake_logs(*, lines: int = 50) -> str:
        seen.append(("logs", lines))
        return "ok-log"

    monkeypatch.setattr("atlas.cloud_computer_smolvm.run_in_smolvm", fake_up)
    monkeypatch.setattr("atlas.cloud_computer_smolvm.smolvm_checkpoint", fake_checkpoint)
    monkeypatch.setattr("atlas.cloud_computer_smolvm.smolvm_rewind", fake_rewind)
    monkeypatch.setattr("atlas.cloud_computer_smolvm.smolvm_logs", fake_logs)

    cli.main(["cloud-computer", "smolvm", "--port", "18795", "--storage", "40"])
    cli.main(["cloud-computer", "smolvm", "checkpoint", "snap1", "--force"])
    cli.main(["cloud-computer", "smolvm", "rewind", "snap1"])
    cli.main(["cloud-computer", "smolvm", "rewind", "snap1", "--port", "18796"])
    cli.main(["cloud-computer", "smolvm", "logs", "--lines", "10"])

    assert seen == [
        ("up", SmolvmOptions(port=18795, image="debian:13-slim", storage_gb=40)),
        ("checkpoint", ("snap1", True)),
        ("rewind", ("snap1", None)),
        ("rewind", ("snap1", 18796)),
        ("logs", 10),
    ]
    out = capsys.readouterr().out
    assert "http://127.0.0.1:18795" in out
    assert "ok-log" in out
