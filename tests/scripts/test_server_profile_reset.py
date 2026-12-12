"""`profilectl reset <name> --email <email> [--next-tester]` resets a test profile in one command:
only the profile whose Account has that email, with every unit of it stopped, backed up into a
folder of its own that the daily backups never prune, then wiped by its own `atlas
forget-everything`, which gets the server's keys, slice and sandbox as its units do, and
compacted. With `--next-tester`, the last tester's computers are signed out while it is still
stopped, as `profilectl rotate-token` signs them out, and the line the next tester pastes is
printed; a plain reset signs nobody out. The units that were running or restarting start again
whatever step fails, and every error says what was done and names the backup, even when
stopping or starting them fails too. A reset's backup, restored, puts back the files it deleted
and moves aside those made since."""

import json
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import profile_backup
import profile_reset
import profilectl
import profiles
import pytest

from atlas import paths

backups = profiles.backups

JORDAN = profiles.Profile("jordanatlas")
AS_PROFILE = profiles.as_profile
# What a reset for the next tester deletes beside the database: the files Atlas made, those sent
# in chats and the results a chat's run saved.
FILES = {
    "published/5f/acme-plan.pdf": b"%PDF-1.7 Acme plan",
    "message_files/9a/pipeline.xlsx": b"PK pipeline",
    "saved/c3/result.json": b'{"rows": 12}',
}


class Server:
    """One profile with an Account, and what was run on it."""

    def __init__(self) -> None:
        self.ran: list[tuple[str, ...]] = []
        self.atlas: list[tuple[str, ...]] = []
        self.states = dict.fromkeys(JORDAN.units, "active")
        self.failing: str | None = None
        self.start_fails = False
        self.stop_fails_at: str | None = None
        self.backed_up_before_forgetting: bool | None = None
        self.profile_token = "token"
        self.reached_with: list[str | None] = []
        self.last_testers_keys: list[str] = []

    @property
    def running(self) -> set[str]:
        """The units running, or starting again after a crash."""
        return {unit for unit, state in self.states.items() if state in ("active", "activating")}

    def gateway(self) -> tuple[str | None, list[str]]:
        """The profile token the gateway holds, and the last tester's keys it still lets in."""
        with profiles.open_accounts() as accounts:
            live = [key for key in self.last_testers_keys if accounts.device_for(key)]
            return accounts.profile_token(JORDAN.name), live

    def signs_in(self, key: str) -> bool:
        with profiles.open_accounts() as accounts:
            device = accounts.device_for(key)
            return device is not None and device.kind == "desktop"

    def notes(self) -> list[str]:
        with sqlite3.connect(paths.database(JORDAN.atlas_home)) as reading:
            found = [body for (body,) in reading.execute("SELECT body FROM notes")]
        reading.close()
        return found

    def resets(self) -> list[Path]:
        folder = paths.PROFILE_BACKUPS / JORDAN.name / backups.RESETS
        return sorted(folder.iterdir()) if folder.is_dir() else []

    def files(self) -> dict[str, bytes]:
        home = JORDAN.atlas_home
        return {
            name: (home / name).read_bytes() for name in FILES if (home / name).is_file()
        }  # fmt: skip


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Server:
    made = Server()
    monkeypatch.setattr(paths, "PROFILE_HOMES", tmp_path / "profiles")
    monkeypatch.setattr(paths, "PROFILE_BACKUPS", tmp_path / "backups")
    (tmp_path / "gateway").mkdir()
    monkeypatch.setattr(paths, "GATEWAY_ACCOUNTS", tmp_path / "gateway" / "accounts.db")
    monkeypatch.setattr(backups, "SPARE_DISK", 0.0)
    monkeypatch.setattr(profilectl, "LOCK", tmp_path / "profilectl.lock")
    monkeypatch.setattr(paths, "SERVER_URL", tmp_path / "server-url")
    paths.SERVER_URL.write_text("https://atlas.example.com\n")
    monkeypatch.setattr(paths, "GATEWAY_REGISTRY", tmp_path / "gateway" / "registry.json")
    paths.GATEWAY_REGISTRY.write_text(
        json.dumps({"profiles": {JORDAN.name: {"token_sha256": "the shared key's"}}})
    )
    home = JORDAN.atlas_home
    home.mkdir(parents=True)
    with sqlite3.connect(paths.database(home)) as writing:
        writing.execute("PRAGMA journal_mode=WAL")
        writing.execute("CREATE TABLE notes (body TEXT)")
        writing.execute("INSERT INTO notes VALUES ('before the reset')")
    writing.close()
    for name, body in FILES.items():
        (home / name).parent.mkdir(parents=True)
        (home / name).write_bytes(body)
    with profiles.open_accounts() as accounts:
        accounts.set_profile_token(JORDAN.name, "token")
        account = accounts.make_account("Jordan@Example.com", profile=JORDAN.name)
        for computer in ("Jordan's Mac", "Jordan's phone"):
            made.last_testers_keys.append(accounts.add_device(account.id, "desktop", computer)[1])

    def run(*command: str) -> None:
        made.ran.append(command)
        if command[:2] == ("systemctl", "stop"):
            for unit in command[2:]:
                if unit == made.stop_fails_at:
                    raise subprocess.CalledProcessError(1, list(command))
                made.states[unit] = "inactive"
        if command[:2] == ("systemctl", "start"):
            if made.start_fails:
                raise subprocess.CalledProcessError(1, list(command))
            made.states.update(dict.fromkeys(command[2:], "active"))

    def is_active(command: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        assert command[:2] == ["systemctl", "is-active"], command
        states = [made.states[unit] for unit in command[2:] if not unit.startswith("-")]
        found = 0 if states and all(state == "active" for state in states) else 3
        return subprocess.CompletedProcess(command, found, "".join(f"{s}\n" for s in states), "")

    def as_profile(
        profile: profiles.Profile,
        *args: str,
        stdin: str | None = None,
        server_keys: bool = False,
        to_stderr: bool = False,
    ) -> None:
        assert profile == JORDAN
        assert args[0] == "token" or not made.running, "the engine runs while it is wiped"
        made.atlas.append(args)
        if args[0] in ("forget-everything", "compact"):
            print(f"atlas {args[0]}'s report", file=sys.stderr if to_stderr else sys.stdout)
        if args[0] == "forget-everything":
            made.backed_up_before_forgetting = bool(made.resets())
        if made.failing == args[0]:
            raise subprocess.CalledProcessError(1, ["atlas", *args])
        if args == ("token", "set"):
            assert stdin
            made.profile_token = stdin
        if args[0] == "forget-everything":
            with sqlite3.connect(paths.database(JORDAN.atlas_home)) as writing:
                writing.execute("DELETE FROM notes")
            writing.close()
            for name in FILES if "--next-tester" in args else ():
                (JORDAN.atlas_home / name).unlink(missing_ok=True)

    def reachable(profile: profiles.Profile, token: str | None = None) -> None:
        assert profile.unit in made.running and token == made.profile_token, "not reachable"
        made.reached_with.append(token)

    def write_registry(registry: dict[str, Any]) -> None:
        paths.GATEWAY_REGISTRY.write_text(json.dumps(registry))

    monkeypatch.setattr(profiles, "run", run)
    monkeypatch.setattr(subprocess, "run", is_active)
    monkeypatch.setattr(profiles, "as_profile", as_profile)
    monkeypatch.setattr(profiles, "wait_until_reachable", reachable)
    monkeypatch.setattr(profiles, "write_registry", write_registry)
    return made


def reset(*options: str) -> None:
    profilectl.main(["reset", JORDAN.name, "--email", "jordan@example.com", *options])


def printed_key(out: str) -> str:
    """The key in the line the next tester pastes."""
    keys = set(re.findall(r'"token": "([0-9a-f]{64})"', out))
    assert len(keys) == 1, out
    return keys.pop()


def test_a_reset_backs_up_then_forgets_and_compacts_with_the_profile_stopped(
    server: Server,
) -> None:
    backup = profile_reset.reset(JORDAN, email="jordan@example.COM", next_tester=True)

    assert sorted(server.atlas) == [
        ("compact",),
        ("forget-everything", "--next-tester"),
        ("token", "set"),
    ]
    assert server.backed_up_before_forgetting is True
    assert server.resets() == [backup]
    restored = backups.restore_into(backup, backup.parent.parent / "drill")
    assert restored.rows == {"notes": 1}
    assert server.notes() == []
    assert server.ran == [
        ("systemctl", "stop", *JORDAN.units),
        ("systemctl", "start", *JORDAN.units),
    ]
    assert server.running == set(JORDAN.units)


def test_without_next_tester_the_command_keeps_them(server: Server) -> None:
    profile_reset.reset(JORDAN, email="jordan@example.com", next_tester=False)

    assert sorted(server.atlas) == [("compact",), ("forget-everything",)]


def test_a_next_tester_reset_signs_the_last_tester_out_and_prints_the_next_testers_line(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    reset("--next-tester")

    out = capsys.readouterr().out
    token, still_in = server.gateway()
    assert server.profile_token != "token"
    assert token == server.profile_token
    assert still_in == []
    assert not JORDAN.has_shared_key()
    assert server.reached_with == [server.profile_token]
    assert server.signs_in(printed_key(out))
    assert str(server.resets()[0]) in out
    assert server.running == set(JORDAN.units)


def test_with_json_the_next_testers_key_and_the_backup_are_all_it_prints_on_stdout(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    reset("--next-tester", "--json")

    said = capsys.readouterr()
    assert "atlas forget-everything's report" in said.err
    printed = json.loads(said.out)
    assert printed["name"] == JORDAN.name
    assert printed["server_url"] == "https://atlas.example.com"
    assert printed["backup"] == str(server.resets()[0])
    assert server.signs_in(printed["token"])
    assert server.gateway() == (server.profile_token, [])


def test_rotate_token_still_signs_every_computer_out_as_a_next_tester_reset_does(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    profilectl.main(["rotate-token", JORDAN.name])

    out = capsys.readouterr().out
    assert server.profile_token != "token"
    assert server.gateway() == (server.profile_token, [])
    assert not JORDAN.has_shared_key()
    assert server.reached_with == [server.profile_token]
    assert server.signs_in(printed_key(out))
    assert (server.ran, server.resets(), server.notes()) == ([], [], ["before the reset"])


def test_json_without_next_tester_is_refused_and_nothing_changes(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as refused:
        reset("--json")

    assert refused.value.code == 2
    assert "--next-tester" in capsys.readouterr().err
    assert (server.ran, server.atlas, server.resets()) == ([], [], [])


def test_a_plain_reset_leaves_the_token_and_every_device_alone(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    reset()

    out = capsys.readouterr().out
    assert server.gateway() == ("token", server.last_testers_keys)
    assert server.profile_token == "token"
    assert JORDAN.has_shared_key()
    assert '"token"' not in out
    assert str(server.resets()[0]) in out


def test_a_stopped_profile_is_still_signed_out_and_stays_stopped(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    server.states = dict.fromkeys(JORDAN.units, "inactive")

    reset("--next-tester")

    out = capsys.readouterr().out
    assert server.running == set()
    assert server.gateway() == (server.profile_token, [])
    assert server.profile_token != "token"
    assert server.reached_with == []
    assert not JORDAN.has_shared_key()
    assert server.signs_in(printed_key(out))


def refused(*_: Any) -> None:
    raise sqlite3.OperationalError("database is locked")


@pytest.mark.parametrize(
    ("part", "breaks"),
    [
        ("the profile's new token", None),
        ("the gateway's new token", "set_profile_token"),
        ("its Devices", "sign_out_every"),
    ],
)
@pytest.mark.parametrize("state", ["active", "inactive"])
def test_when_signing_out_fails_the_error_names_the_part_the_backup_and_rotate_token(
    server: Server,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    part: str,
    breaks: str | None,
    state: str,
) -> None:
    server.states = dict.fromkeys(JORDAN.units, state)
    if breaks is None:
        server.failing = "token"
    else:
        monkeypatch.setattr(profiles.Accounts, breaks, refused)

    with pytest.raises(SystemExit) as failed:
        reset("--next-tester")

    said = str(failed.value.code)
    assert part in said and f"profilectl rotate-token {JORDAN.name}" in said
    assert "running" not in said
    assert str(server.resets()[0]) in said
    assert server.notes() == []
    assert server.running == (set(JORDAN.units) if state == "active" else set())
    assert '"token"' not in capsys.readouterr().out


def test_when_only_the_wait_for_the_api_fails_the_error_says_the_last_tester_is_signed_out(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    def silent(profile: profiles.Profile, token: str | None = None) -> None:
        profiles.die(f"profile {profile.name} doesn't answer on its socket (no answer)")

    monkeypatch.setattr(profiles, "wait_until_reachable", silent)

    with pytest.raises(SystemExit) as failed:
        reset("--next-tester")

    said = str(failed.value.code)
    assert "is signed out" in said and "doesn't answer" in said and "rotate-token" in said
    assert str(server.resets()[0]) in said
    assert server.gateway() == (server.profile_token, [])


def test_a_failed_stop_changes_nothing_and_starts_again_what_it_stopped(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    server.stop_fails_at = JORDAN.units[1]

    with pytest.raises(SystemExit) as failed:
        reset("--next-tester")

    said = str(failed.value.code)
    assert "systemctl stop" in said and "nothing was changed" in said
    assert server.running == set(JORDAN.units)
    assert (server.resets(), server.atlas, server.notes()) == ([], [], ["before the reset"])
    assert server.gateway() == ("token", server.last_testers_keys)


def test_rotate_token_on_a_stopped_profile_signs_out_without_waiting_and_says_it_is_stopped(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    server.states = dict.fromkeys(JORDAN.units, "inactive")

    profilectl.main(["rotate-token", JORDAN.name])

    out = capsys.readouterr().out
    assert server.reached_with == []
    assert server.gateway() == (server.profile_token, [])
    assert server.signs_in(printed_key(out))
    assert "stopped" in out
    assert server.running == set()


def test_when_starting_again_fails_the_last_tester_is_signed_out_and_the_error_says_it_was_reset(
    server: Server,
) -> None:
    server.start_fails = True

    with pytest.raises(SystemExit) as failed:
        reset("--next-tester")

    said = str(failed.value.code)
    assert "is reset" in said and "signed out" in said and "systemctl start" in said
    assert str(server.resets()[0]) in said
    assert server.notes() == []
    assert server.profile_token != "token"
    assert server.gateway() == (server.profile_token, [])
    assert not JORDAN.has_shared_key()


def test_when_compacting_fails_after_the_wipe_the_last_tester_is_still_signed_out(
    server: Server,
) -> None:
    server.failing = "compact"

    with pytest.raises(SystemExit) as failed:
        reset("--next-tester")

    said = str(failed.value.code)
    assert "compact" in said and "signed out" in said
    assert str(server.resets()[0]) in said
    assert server.profile_token != "token"
    assert server.gateway() == (server.profile_token, [])
    assert server.running == set(JORDAN.units)


def test_another_email_is_refused_and_nothing_changes(server: Server) -> None:
    with pytest.raises(profiles.ProfileError, match="nothing"):
        profile_reset.reset(JORDAN, email="sasha@example.com", next_tester=True)

    assert (server.ran, server.atlas, server.resets()) == ([], [], [])
    assert server.notes() == ["before the reset"]


def test_a_profile_with_no_account_email_is_refused(
    server: Server, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(paths, "GATEWAY_ACCOUNTS", tmp_path / "gateway" / "other.db")

    with pytest.raises(profiles.ProfileError, match="nothing"):
        profile_reset.reset(JORDAN, email="jordan@example.com", next_tester=True)

    assert (server.ran, server.atlas) == ([], [])


def test_no_room_for_the_backup_is_refused_before_anything_stops(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backups, "SPARE_DISK", 1.0)

    with pytest.raises(profiles.ProfileError, match="room"):
        profile_reset.reset(JORDAN, email="jordan@example.com", next_tester=True)

    assert (server.ran, server.atlas, server.resets()) == ([], [], [])


@pytest.mark.parametrize("step", ["forget-everything", "compact"])
def test_a_failing_step_starts_the_profile_again_and_says_which(server: Server, step: str) -> None:
    server.failing = step

    with pytest.raises(profiles.ProfileError, match=step) as failed:
        profile_reset.reset(JORDAN, email="jordan@example.com", next_tester=True)

    assert str(server.resets()[0]) in str(failed.value)
    assert server.running == set(JORDAN.units)
    assert server.ran[-1] == ("systemctl", "start", *JORDAN.units)


def test_when_starting_again_fails_too_the_error_still_names_the_failed_step_and_the_backup(
    server: Server,
) -> None:
    server.failing, server.start_fails = "forget-everything", True

    with pytest.raises(profiles.ProfileError, match="forget-everything") as failed:
        profile_reset.reset(JORDAN, email="jordan@example.com", next_tester=True)

    assert str(server.resets()[0]) in str(failed.value)
    assert f"systemctl start {' '.join(JORDAN.units)}" in str(failed.value)


@pytest.mark.parametrize(
    ("state", "started_again"),
    [("activating", JORDAN.units), ("failed", JORDAN.units[:1]), ("inactive", JORDAN.units[:1])],
)
def test_every_unit_is_stopped_and_only_those_running_or_restarting_start_again(
    server: Server, state: str, started_again: tuple[str, ...]
) -> None:
    worker = JORDAN.units[1]
    server.states[worker] = state

    profile_reset.reset(JORDAN, email="jordan@example.com", next_tester=True)

    assert server.ran == [
        ("systemctl", "stop", *JORDAN.units),
        ("systemctl", "start", *started_again),
    ]


def test_a_stopped_profile_stays_stopped(server: Server) -> None:
    server.states = dict.fromkeys(JORDAN.units, "inactive")

    profile_reset.reset(JORDAN, email="jordan@example.com", next_tester=True)

    assert server.ran == [("systemctl", "stop", *JORDAN.units)]
    assert server.running == set()


def test_resetting_twice_keeps_both_backups_and_the_daily_round_never_prunes_them(
    server: Server,
) -> None:
    first = profile_reset.reset(JORDAN, email="jordan@example.com", next_tester=True)
    second = profile_reset.reset(JORDAN, email="jordan@example.com", next_tester=True)

    backups.prune(paths.PROFILE_BACKUPS / JORDAN.name, keep=1)

    assert server.resets() == sorted([first, second])
    assert server.notes() == []


def test_a_next_tester_resets_backup_holds_the_files_it_deletes_and_its_restore_puts_them_back(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = profile_reset.reset(JORDAN, email="jordan@example.com", next_tester=True)
    assert server.files() == {}

    def systemctl(*command: str) -> None:
        server.ran.append(command)

    def running(profile: profiles.Profile) -> bool:
        return False

    monkeypatch.setattr(profile_backup.profiles, "run", systemctl)
    monkeypatch.setattr(profile_backup, "running", running)

    profile_backup.restore_profile(backup, JORDAN)

    assert server.files() == FILES
    assert server.notes() == ["before the reset"]


def test_restoring_a_resets_backup_moves_aside_a_files_folder_made_after_it(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.rmtree(JORDAN.atlas_home / "saved")
    backup = profile_reset.reset(JORDAN, email="jordan@example.com", next_tester=True)
    newer = JORDAN.atlas_home / "saved" / "d4" / "result.json"
    newer.parent.mkdir(parents=True)
    newer.write_bytes(b'{"rows": 3}')

    def systemctl(*command: str) -> None:
        server.ran.append(command)

    def running(profile: profiles.Profile) -> bool:
        return False

    monkeypatch.setattr(profile_backup.profiles, "run", systemctl)
    monkeypatch.setattr(profile_backup, "running", running)

    aside = profile_backup.restore_profile(backup, JORDAN)

    assert not (JORDAN.atlas_home / "saved").exists()
    assert (aside / "saved" / "d4" / "result.json").read_bytes() == b'{"rows": 3}'
    assert server.notes() == ["before the reset"]


def test_a_daily_backup_still_leaves_those_files_out(server: Server) -> None:
    daily = profile_backup.back_up(JORDAN, profile_backup.Settings(), None)

    held = backups.restore_into(daily, daily.parent / "drill")

    assert [name for name in held.files if name in FILES] == []


def test_the_forget_step_gets_the_servers_keys_from_systemd_as_the_profiles_units_do(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran: list[list[str]] = []
    written_to: list[object] = []

    def recorded(command: list[str], **given: Any) -> subprocess.CompletedProcess[str]:
        ran.append(command)
        written_to.append(given.get("stdout"))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", recorded)

    AS_PROFILE(JORDAN, "forget-everything", "--next-tester", server_keys=True, to_stderr=True)

    [command] = ran
    assert written_to == [sys.stderr]
    assert command[0] == "systemd-run"
    assert f"--property=EnvironmentFile={paths.SERVER_KEYS}" in command
    assert {f"--uid={JORDAN.user}", f"--setenv=ATLAS_HOME={JORDAN.atlas_home}"} <= set(command)
    assert command[-3:] == [str(profiles.ATLAS), "forget-everything", "--next-tester"]


def test_the_forget_step_runs_in_the_profiles_slice_and_sandbox_as_its_engine_does(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ran: list[list[str]] = []

    def recorded(command: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        ran.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", recorded)
    monkeypatch.setattr(profiles, "UNITS", tmp_path)
    JORDAN.unit_drop_ins.mkdir()
    (JORDAN.unit_drop_ins / "cloud-computer.conf").write_text(
        "# Written by profilectl.\n[Service]\nIPAddressAllow=10.0.1.5/32\n"
    )
    template = Path(__file__).parents[2] / "infra/server/systemd/atlas-serve@.service"
    service = template.read_text().split("[Service]")[1].split("[Install]")[0]
    sandbox = service[service.index("NoNewPrivileges=") :].replace("%i", JORDAN.name)
    properties = [line for line in sandbox.splitlines() if line and not line.startswith("#")]

    AS_PROFILE(JORDAN, "forget-everything", "--next-tester", server_keys=True, to_stderr=True)

    [command] = ran
    assert f"--slice=atlas-{JORDAN.name}.slice" in command
    assert len(properties) > 20
    missing = [each for each in properties if f"--property={each}" not in command]
    assert missing == []
    assert "--property=IPAddressAllow=10.0.1.5/32" in command
