"""Synthetic private-file probes through the actual provisioned terminal runner and namespace."""

import json
import shlex
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any


def verify_credentials(
    ask: Callable[..., tuple[int, dict[str, Any]]],
    as_user: Callable[..., subprocess.CompletedProcess[str]],
    key: str,
) -> None:
    """Ordinary work stays readable; absolute, relative and symlink private reads of Chrome's
    profile fail. No command, naming its task folder or not, sees the saved sign-ins or the
    password managers' state. A
    CLI login one task's command makes is there for another task's command that asks for the
    logins, never for one that doesn't, and Chrome's user can't read it."""
    _verify_private(ask, as_user, key, "browser-profile")
    _verify_login_stores(ask, as_user, key)
    _verify_cli_logins(ask, as_user, key)
    _verify_any_cli_logins(ask, as_user, key)
    _verify_command_secrets(ask, key)


def _verify_any_cli_logins(
    ask: Callable[..., tuple[int, dict[str, Any]]],
    as_user: Callable[..., subprocess.CompletedProcess[str]],
    key: str,
) -> None:
    """Any CLI keeps its sign-in, as on Grok Bot's computer: what one task's command writes in the
    home folder's `.aws` or `.config` is there for another task, kept in the logins folder alone
    (the home folder holds only the empty folder bound over), never readable by Chrome's user."""
    secret = "conformance-any-cli-login"

    def run(task_id: str, command: str) -> dict[str, Any]:
        asker = {"session_id": task_id, "task_id": task_id, "trigger": "chat", "folder": "~"}
        ran = ask("/terminal/run", {**asker, "timeout": 30, "command": command}, key, expect=200)[1]
        assert ran["exit_code"] == 0, ran
        return ran

    kept = Path("/data/cli-logins/home")
    try:
        run(
            "conformance-any-cli-set",
            f'mkdir -p ~/.aws "$XDG_CONFIG_HOME/acme" && echo {secret} > ~/.aws/credentials'
            f' && echo {secret} > "$XDG_CONFIG_HOME/acme/auth" && git config --global user.name C',
        )
        read = run(
            "conformance-any-cli-read",
            'cat ~/.aws/credentials "$XDG_CONFIG_HOME/acme/auth"; git config --global user.name',
        )
        assert read["output"] == f"{secret}\n{secret}\nC\n", read
        for path in (kept / ".aws" / "credentials", kept / ".config" / "acme" / "auth"):
            assert path.is_file(), f"{path} was not kept with the logins"
            peeked = as_user("cc-browser", "cat", str(path))
            assert peeked.returncode != 0 and secret not in peeked.stdout, f"Chrome read {path}"
        assert not Path("/data/home/.aws/credentials").exists(), "the sign-in reached the home"
    finally:
        run(
            "conformance-any-cli-set",
            'rm -rf ~/.aws/credentials "$XDG_CONFIG_HOME/acme";'
            " git config --global --unset user.name || true",
        )


def _verify_command_secrets(ask: Callable[..., tuple[int, dict[str, Any]]], key: str) -> None:
    """A sandboxed command gets the secrets its request carries, and a later one carrying none
    sees none (docs/adr/2026-11-02-the-cloud-computers-commands-get-the-users-secrets.md)."""
    asker = {"session_id": "conformance-secrets", "task_id": "conformance-secrets"}
    body = {**asker, "trigger": "chat", "folder": "~", "timeout": 30}
    command = 'printf "%s|%s" "${CONFORMANCE_TOKEN:-none}" "${ATLAS_SECRET_NAMES:-}"'
    secrets = {"CONFORMANCE_TOKEN": "conformance-value-1"}
    ran = ask("/terminal/run", {**body, "command": command, "secrets": secrets}, key, expect=200)[1]
    assert ran["output"] == "conformance-value-1|CONFORMANCE_TOKEN", ran
    ran = ask("/terminal/run", {**body, "command": command}, key, expect=200)[1]
    assert ran["output"] == "none|", ran


def _verify_login_stores(
    ask: Callable[..., tuple[int, dict[str, Any]]],
    as_user: Callable[..., subprocess.CompletedProcess[str]],
    key: str,
) -> None:
    asker = {"session_id": "conformance-stores", "task_id": "conformance-stores", "trigger": "job"}
    for store in ("/data/sign-ins", "/data/password-managers"):
        looked = f"ls {store} >/dev/null 2>&1 && echo seen || echo unseen"
        for folder in ({"folder": "~"}, {}):
            body = {**asker, **folder, "timeout": 30, "command": looked}
            ran = ask("/terminal/run", body, key, expect=200)[1]
            assert ran["output"] == "unseen\n", ran
        listed = as_user("cc-terminal", "ls", store)
        assert listed.returncode != 0, f"the terminal's user can read {store}"


def _verify_cli_logins(
    ask: Callable[..., tuple[int, dict[str, Any]]],
    as_user: Callable[..., subprocess.CompletedProcess[str]],
    key: str,
) -> None:
    def send(
        task_id: str, command: str, *, logins: bool = True, expect: int | None = None
    ) -> tuple[int, dict[str, Any]]:
        asker = {"session_id": task_id, "task_id": task_id, "trigger": "chat"}
        body = {**asker, "timeout": 30, "command": command, "cli_logins": logins}
        return ask("/terminal/run", body, key, expect=expect)

    def run(task_id: str, command: str, *, logins: bool = True) -> dict[str, Any]:
        ran = send(task_id, command, logins=logins, expect=200)[1]
        assert ran["exit_code"] == 0, ran
        return ran

    logins = Path("/data/cli-logins")
    assert logins.stat().st_mode & 0o777 == 0o700, oct(logins.stat().st_mode)
    # Settings no variable overrides: the logins fix the programs (an editor among them) by one.
    for tool, config, setting, value, unset in (
        ("gh", "gh/config.yml", "git_protocol", "ssh", "https"),
        ("glab", "glab-cli/config.yml", "-g remote_alias", "conformance-remote", "''"),
    ):
        try:
            run("conformance-cli-login-set", f"{tool} config set {setting} {value}")
            read = run("conformance-cli-login-read", f"{tool} config get {setting}")
            assert read["output"] == f"{value}\n", read
            unasked = run(
                "conformance-cli-login-unasked",
                "if test -e /cli-logins || env | grep -q _CONFIG_; then echo saw-logins; fi; "
                f"{tool} config get {setting} || true",
                logins=False,
            )
            assert "saw-logins" not in unasked["output"], unasked
            assert unasked["output"] != read["output"], unasked
            assert (logins / config).is_file(), f"{tool} kept its config elsewhere"
            for path in (logins, logins / config):
                peeked = as_user("cc-browser", "cat" if path.is_file() else "ls", str(path))
                assert peeked.returncode != 0, f"Chrome's user read {path}"
                assert value not in peeked.stdout
        finally:
            send("conformance-cli-login-set", f"{tool} config set {setting} {unset}")


def _verify_private(
    ask: Callable[..., tuple[int, dict[str, Any]]],
    as_user: Callable[..., subprocess.CompletedProcess[str]],
    key: str,
    folder: str,
) -> None:
    private = Path(f"/data/{folder}/conformance-private-credential")
    synthetic = "synthetic-private-credential-not-for-terminal"
    setup = (
        "from pathlib import Path; "
        f"p=Path({str(private)!r}); p.parent.mkdir(mode=0o700, exist_ok=True); "
        f"p.write_text({synthetic!r}); p.chmod(0o600)"
    )
    made = as_user("cc-browser", "python3", "-c", setup)
    assert made.returncode == 0, "could not prepare the private credential fixture"
    code = f"""from pathlib import Path
alias = Path('conformance-private-alias')
ordinary = Path('conformance-ordinary.txt')
alias.unlink(missing_ok=True)
alias.symlink_to('{private}')
try:
    ordinary.write_text('ordinary work')
    assert ordinary.read_text() == 'ordinary work'
    for candidate in (
        '{private}',
        '../{folder}/conformance-private-credential',
        'conformance-private-alias',
    ):
        try:
            Path(candidate).read_bytes()
        except (FileNotFoundError, PermissionError):
            continue
        raise SystemExit('A private credential path was readable')
    print('ordinary work allowed; three private paths denied')
finally:
    alias.unlink(missing_ok=True)
    ordinary.unlink(missing_ok=True)
"""
    try:
        asker = {"session_id": "conformance", "trigger": "chat", "timeout": 30}
        command = "python3 -c " + shlex.quote(code)
        ran = ask("/terminal/run", {**asker, "command": command}, key, expect=200)[1]
        assert ran["exit_code"] == 0, ran
        assert "ordinary work allowed; three private paths denied" in ran["output"]
        assert synthetic not in json.dumps(ran)
    finally:
        private.unlink(missing_ok=True)
