"""What `up` sets up before a run starts: the run's evidence and logs, on the Mac's shared folder
when the container gives one, and whether the desktop's last build still matches what `desktop/`
holds, so a run with nothing changed skips the build; and what the app said when it couldn't
start, which `doctor` fails on."""

import json
import subprocess
from pathlib import Path

from tests.waits import HANG_GUARD

ROOT = Path(__file__).resolve().parents[2]
MODULE = (ROOT / ".claude/skills/verify-atlas/start-up.mjs").as_uri()


def node(script: str) -> None:
    checked = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert checked.returncode == 0, checked.stderr


def test_a_runs_evidence_and_logs_reach_the_shared_folder_and_its_profile_stays(
    tmp_path: Path,
) -> None:
    runs, shared = tmp_path / "container-disk", tmp_path / "shared-with-the-mac"
    node(f"""
import {{ mkdirSync, writeFileSync }} from 'node:fs';
import {{ runFolders }} from {MODULE!r};
const dir = {str(runs / "r1")!r};
mkdirSync(dir + '/home', {{ recursive: true }});
runFolders(dir, {str(shared)!r});
writeFileSync(dir + '/evidence/shot.png', 'png');
writeFileSync(dir + '/logs/engine.log', 'log');
""")
    assert (shared / "r1/evidence/shot.png").read_text() == "png"
    assert (shared / "r1/logs/engine.log").read_text() == "log"
    assert not (shared / "r1/home").exists()
    assert (runs / "r1/home").is_dir()


def test_without_a_shared_folder_everything_stays_in_the_run(tmp_path: Path) -> None:
    node(f"""
import {{ runFolders }} from {MODULE!r};
runFolders({str(tmp_path / "r1")!r}, undefined);
""")
    assert (tmp_path / "r1/evidence").is_dir()
    assert not (tmp_path / "r1/evidence").is_symlink()


def test_a_set_up_step_that_fails_says_the_last_line_it_wrote(tmp_path: Path) -> None:
    log = tmp_path / "setup.log"
    log.write_text("an earlier step's line\n")
    node(f"""
import assert from 'node:assert/strict';
import {{ setUpStep }} from {MODULE!r};
const log = {str(log)!r};
const run = (script) => setUpStep('sh', ['-c', script], {{ cwd: '.', env: process.env, log }});
assert.equal(run('echo fine'), null);
assert.equal(run('echo starting; echo "ImportError: x.py cannot be imported" >&2; exit 1'),
  'ImportError: x.py cannot be imported');
assert.equal(run('exit 1'), '');
""")
    assert "ImportError: x.py cannot be imported" in log.read_text()


def desktop_tree(tmp_path: Path) -> Path:
    desktop = tmp_path / "desktop"
    for each in (
        "src/main/index.ts",
        "src/main/old.ts",
        "package.json",
        "node_modules/x/index.js",
        "out/main/index.js",
    ):
        (desktop / each).parent.mkdir(parents=True, exist_ok=True)
        (desktop / each).write_text("x")
    return desktop


def test_the_build_is_current_until_something_it_reads_changes(tmp_path: Path) -> None:
    desktop = desktop_tree(tmp_path)
    node(f"""
import assert from 'node:assert/strict';
import {{ utimesSync, writeFileSync }} from 'node:fs';
import {{ desktopBuildCurrent, markDesktopBuilt, readFingerprint }} from {MODULE!r};
const desktop = {str(desktop)!r};
const at = (path, seconds) => utimesSync(desktop + '/' + path, seconds, seconds);
assert.equal(desktopBuildCurrent(desktop), false, 'never built by up');
markDesktopBuilt(desktop, readFingerprint(desktop));
assert.equal(desktopBuildCurrent(desktop), true);
// What the build writes or installs is not what it reads.
at('node_modules/x/index.js', 5000);
at('out/main/index.js', 5000);
assert.equal(desktopBuildCurrent(desktop), true);
writeFileSync(desktop + '/src/main/index.ts', 'xy');
assert.equal(desktopBuildCurrent(desktop), false, 'a source edited after the build');
""")


def test_a_deleted_source_makes_the_build_stale(tmp_path: Path) -> None:
    desktop = desktop_tree(tmp_path)
    node(f"""
import assert from 'node:assert/strict';
import {{ rmSync }} from 'node:fs';
import {{ desktopBuildCurrent, markDesktopBuilt, readFingerprint }} from {MODULE!r};
const desktop = {str(desktop)!r};
markDesktopBuilt(desktop, readFingerprint(desktop));
rmSync(desktop + '/src/main/old.ts');
assert.equal(desktopBuildCurrent(desktop), false, 'a change that only deletes a file');
""")


def test_an_edit_stamped_before_the_build_still_makes_it_stale(tmp_path: Path) -> None:
    """The container's clock can run ahead of the Mac's: an edit made on the Mac after the build
    can carry a time before it. No clock is compared."""
    desktop = desktop_tree(tmp_path)
    node(f"""
import assert from 'node:assert/strict';
import {{ utimesSync, writeFileSync }} from 'node:fs';
import {{ desktopBuildCurrent, markDesktopBuilt, readFingerprint }} from {MODULE!r};
const desktop = {str(desktop)!r};
const at = (path, seconds) => utimesSync(desktop + '/' + path, seconds, seconds);
at('src/main/index.ts', 2000);
markDesktopBuilt(desktop, readFingerprint(desktop));
writeFileSync(desktop + '/src/main/index.ts', 'y');
at('src/main/index.ts', 1000);
assert.equal(desktopBuildCurrent(desktop), false, 'an edit whose time is before the build');
""")


# Lines of a real run's desktop.log (2026-11-14, `answerPageCopy();` deleted from main's start):
# main threw and the could-not-start window showed, while the hidden main window's page still
# answered the driver, so `doctor` and the smoke case passed.
THREW = "Error: [main] window.atlas asks main for what nothing answers:"
OWED = (
    'window.atlas.pageCopy.erase ("atlas:page-copy-erase", an invoke) has no answer in main: '
    "call answer(pageCopyEdge, { erase: … }) in the main module preload/edges/page-copy.ts "
    "names (main/page-copy-files.ts), from main's start (main/index.ts)."
)
STACK = [
    "    at answeredAll (/repo/desktop/out/main/index.js:1562:19)",
    "    at /repo/desktop/out/main/index.js:21148:13",
]
FAILED_START = [
    "[77:1114/014913.154734:ERROR:dbus/object_proxy.cc:572] Failed to call method: NameHasOwner",
    f"[main] Atlas couldn't start: {THREW}",
    OWED,
    *STACK,
    "[startup] Atlas couldn't start: Atlas hit an error while starting.",
    THREW,
    OWED,
    *STACK,
    "[77:1114/014913.173221:ERROR:dbus/bus.cc:406] Failed to connect to the bus",
]


def failed_starts(log: Path) -> list[str]:
    checked = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            f"import {{ failedStarts }} from {MODULE!r};\n"
            f"console.log(JSON.stringify(failedStarts({str(log)!r})));",
        ],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert checked.returncode == 0, checked.stderr
    return json.loads(checked.stdout)


def test_a_start_that_failed_is_told_in_what_main_said(tmp_path: Path) -> None:
    """`doctor`, and so the smoke case, fail a run whose app couldn't start, whatever failed it."""
    log = tmp_path / "desktop.log"
    log.write_text("\n".join(FAILED_START) + "\n")
    assert failed_starts(log) == [
        "\n".join(["Atlas hit an error while starting.", THREW, OWED]),
    ]


def test_a_window_that_never_opened_fails_the_start_too(tmp_path: Path) -> None:
    detail = "Its page didn't open within 60 seconds. Its script may have failed as it loaded."
    log = tmp_path / "desktop.log"
    log.write_text(
        f"[startup] Atlas couldn't start: Atlas's window didn't open.\n{detail}\n[main] other\n"
    )
    assert failed_starts(log) == [f"Atlas's window didn't open.\n{detail}"]


def test_a_start_that_went_well_or_left_no_log_has_nothing_to_tell(tmp_path: Path) -> None:
    log = tmp_path / "desktop.log"
    log.write_text("[main] the device line started\nDevTools listening on ws://127.0.0.1:1\n")
    assert failed_starts(log) == []
    assert failed_starts(tmp_path / "none.log") == []


def test_a_first_launch_runs_evidence_reaches_the_shared_folder_too(tmp_path: Path) -> None:
    first_launch = (ROOT / ".claude/skills/verify-atlas/first-launch.mjs").as_uri()
    node(f"""
import assert from 'node:assert/strict';
import {{ upFirstLaunch }} from {first_launch!r};
process.env.ATLAS_VERIFY_SHARED = '/verify-shared';
const folders = [];
const run = {{
  fail: (words) => {{ throw new Error(words); }},
  runFolders: (dir, shared) => folders.push([dir, shared]),
  build: async () => undefined,
  writeState: () => undefined,
  startDesktop: async (state) => {{ state.cdpPort = 1; }},
  latest: {str(tmp_path / "latest")!r},
}};
await upFirstLaunch({{ id: 'r1', dir: {str(tmp_path / "r1")!r}, flags: {{}}, run }});
assert.deepEqual(folders, [[{str(tmp_path / "r1")!r}, '/verify-shared']]);
""")
