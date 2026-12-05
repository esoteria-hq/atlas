"""`restart` on each kind of run (`restart.mjs`): a run whose engine the installer set up (a first
launch, `--installed`) restarts its app as `up` started it, with no key file read and nothing
written into its profile, and refuses to restart the service's engine; a throwaway run's app
still gets the key file's model key and the profile's Vault key."""

import os
import subprocess
from pathlib import Path

from tests.waits import HANG_GUARD

ROOT = Path(__file__).resolve().parents[2]
MODULE = (ROOT / ".claude/skills/verify-atlas/restart.mjs").as_uri()
MODEL_KEYS = ("OPENAI_API_KEY", "MOONSHOT_API_KEY", "DEEPSEEK_API_KEY")


def _node(script: str) -> subprocess.CompletedProcess[str]:
    shell = {
        name: value
        for name, value in os.environ.items()
        if name not in (*MODEL_KEYS, "ATLAS_VAULT_KEY")
    }
    checked = subprocess.run(
        ["node", "--input-type=module", "-e", f"import * as restart from {MODULE!r};\n{script}"],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
        env=shell,
    )
    assert checked.returncode == 0, checked.stderr
    return checked


def _key_file(tmp_path: Path) -> Path:
    keys = tmp_path / "keys.env"
    keys.write_text("DEEPSEEK_API_KEY=from-the-key-file\nOPENAI_API_KEY=from-the-key-file\n")
    return keys


def test_an_installer_runs_app_restarts_on_its_own_profile_with_no_key_file(
    tmp_path: Path,
) -> None:
    keys = _key_file(tmp_path)
    for kind in ("firstLaunch", "installed"):
        home = tmp_path / kind
        home.mkdir()
        said = _node(f"""
import assert from 'node:assert/strict';
const env = restart.restartEnvironment(
  {{ {kind}: true, home: {str(home)!r} }},
  {{ repo: {str(ROOT)!r}, keyFile: {str(keys)!r} }},
);
assert.equal(env.ATLAS_HOME, {str(home)!r});
for (const name of {list(MODEL_KEYS)!r}) assert.equal(env[name], undefined, name);
assert.equal(env.ATLAS_VAULT_KEY, undefined);
assert.equal(env.ELECTRON_RENDERER_URL, undefined);
""")
        assert "keys.env" not in said.stdout
        assert list(home.iterdir()) == [], f"a {kind} run's restart wrote into its profile"


def test_a_throwaway_runs_app_restarts_with_the_key_files_model_key_and_its_vault_key(
    tmp_path: Path,
) -> None:
    keys = _key_file(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    _node(f"""
import assert from 'node:assert/strict';
const env = restart.restartEnvironment(
  {{ home: {str(home)!r} }},
  {{ repo: {str(ROOT)!r}, keyFile: {str(keys)!r} }},
);
assert.equal(env.ATLAS_HOME, {str(home)!r});
assert.equal(env.DEEPSEEK_API_KEY, 'from-the-key-file');
assert.ok(env.ATLAS_VAULT_KEY);
""")
    assert (home / "verify-vault.key").exists()


def test_restart_engine_on_a_first_launch_run_is_refused_as_the_services(tmp_path: Path) -> None:
    _node(f"""
import assert from 'node:assert/strict';
const fail = (message) => {{ throw new Error(message); }};
const never = () => {{ throw new Error('restart engine started something'); }};
const run = {{ fail, background: never, whileAlive: never, startDesktop: never, health: never }};
const state = {{ firstLaunch: true, home: {str(tmp_path)!r}, dir: {str(tmp_path)!r} }};
await assert.rejects(
  restart.restart('engine', state, {{}}, run),
  /first-launch run's engine is its service's/,
);
""")
