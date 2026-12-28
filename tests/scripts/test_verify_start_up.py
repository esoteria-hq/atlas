"""What `up` sets up before a run starts: its evidence and logs, a skipped build when nothing
changed, and what the app said when it couldn't start."""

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


SHARED_BUILD = """
import assert from 'node:assert/strict';
import { chmodSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync,
  symlinkSync, utimesSync, writeFileSync } from 'node:fs';
import { buildDesktop, buildKey, sharedBuilds } from MODULE;
const at = ROOT;
const shared = at + '/shared';
const builds = at + '/builds.log';
mkdirSync(at + '/bin', { recursive: true });
// The build: says it ran, and writes what it read.
writeFileSync(at + '/bin/bun', `#!/bin/sh
echo built >> ${builds}
mkdir -p "$3/out/main"
cat "$3/src/main/index.ts" "$3/../engine/limits.json" > "$3/out/main/index.js"
[ -z "$SAYS" ] || echo "$SAYS"
`);
chmodSync(at + '/bin/bun', 0o755);
process.env.PATH = `${at}/bin:${process.env.PATH}`;
const ran = () => (existsSync(builds) ? readFileSync(builds, 'utf8').split('\\n').length - 1 : 0);
function checkout(name, source = 'one') {
  const desktop = `${at}/${name}/desktop`;
  mkdirSync(desktop + '/src/main', { recursive: true });
  mkdirSync(`${at}/${name}/engine`, { recursive: true });
  const code = `import x from "../../../engine/limits.json"; ${source}`;
  writeFileSync(desktop + '/src/main/index.ts', code);
  writeFileSync(`${at}/${name}/engine/limits.json`, '{}');
  return desktop;
}
const up = (desktop) => buildDesktop(desktop, `${at}/build.log`, false, shared);
const output = (desktop) => readFileSync(desktop + '/out/main/index.js', 'utf8');
"""


def shared_build(tmp_path: Path, script: str) -> None:
    node(SHARED_BUILD.replace("MODULE", repr(MODULE)).replace("ROOT", repr(str(tmp_path))) + script)


def test_a_second_checkout_of_the_same_files_takes_the_firsts_build(tmp_path: Path) -> None:
    shared_build(
        tmp_path,
        """
const [first, second] = [checkout('a'), checkout('b')];
utimesSync(second + '/src/main/index.ts', 1000, 1000);
assert.equal(await up(first), 'built');
assert.equal(await up(second), 'shared');
assert.equal(output(second), output(first));
assert.equal(ran(), 1);
assert.equal(await up(second), 'current');
""",
    )


def test_a_change_the_build_reads_in_or_out_of_the_desktop_is_built(tmp_path: Path) -> None:
    shared_build(
        tmp_path,
        """
assert.equal(await up(checkout('a')), 'built');
assert.equal(await up(checkout('edited', 'two')), 'built');
const outside = checkout('outside');
writeFileSync(outside + '/../engine/limits.json', '{"most": 1}');
assert.equal(await up(outside), 'built');
assert.match(output(outside), /most/);
const plain = checkout('version');
assert.notEqual(buildKey(plain, {}), buildKey(plain, { ATLAS_DESKTOP_VERSION: '9.9.9' }));
assert.equal(buildKey(plain, {}), buildKey(plain, { HOME: '/elsewhere' }));
writeFileSync(plain + '/package.json', '{"dependencies": {"react": "19"}}');
mkdirSync(plain + '/node_modules/react', { recursive: true });
const holding = (version) => {
  writeFileSync(plain + '/node_modules/react/package.json', JSON.stringify({ version }));
  return buildKey(plain, {});
};
assert.notEqual(holding('19.0.0'), holding('19.1.0'));
""",
    )


def test_a_checkout_builds_again_when_a_file_it_imports_from_outside_changes(
    tmp_path: Path,
) -> None:
    shared_build(
        tmp_path,
        """
const desktop = checkout('a');
assert.equal(await up(desktop), 'built');
assert.equal(await up(desktop), 'current');
writeFileSync(desktop + '/../engine/limits.json', '{"most": 1}');
assert.equal(await up(desktop), 'built');
assert.match(output(desktop), /most/);
writeFileSync(desktop + '/../engine/limits.json', '{}');
assert.equal(await up(desktop), 'shared');
assert.doesNotMatch(output(desktop), /most/);
""",
    )


def test_a_build_without_the_brands_font_is_not_shared(tmp_path: Path) -> None:
    shared_build(
        tmp_path,
        """
process.env.SAYS = 'atlas: building with Hanken Grotesk, since Satoshi could not be fetched';
assert.equal(await up(checkout('a')), 'built');
delete process.env.SAYS;
rmSync(at + '/build.log');
assert.equal(await up(checkout('b')), 'built');
assert.equal(await up(checkout('c')), 'shared');
""",
    )


def test_only_the_newest_shared_builds_are_kept_and_ci_shares_none(tmp_path: Path) -> None:
    shared_build(
        tmp_path,
        """
for (let n = 0; n < 12; n++) await up(checkout(`c${n}`, `source ${n}`));
assert.equal(readdirSync(shared).length, 10);
assert.equal(sharedBuilds({ CI: 'true' }), null);
assert.equal(sharedBuilds({ ATLAS_SATOSHI_FONTS_DIR: '/fonts' }), null);
assert.equal(sharedBuilds({ ATLAS_VERIFY_BUILDS: '/verify-builds' }), '/verify-builds');
""",
    )


def test_a_shared_build_missing_a_file_is_built_again(tmp_path: Path) -> None:
    shared_build(
        tmp_path,
        """
assert.equal(await up(checkout('a')), 'built');
rmSync(`${shared}/${readdirSync(shared)[0]}/main/index.js`);
const second = checkout('b');
assert.equal(await up(second), 'built');
assert.match(output(second), /one/);
assert.equal(await up(checkout('c')), 'shared', 'the whole build replaced the broken one');
""",
    )


def test_a_tree_that_cant_be_read_whole_is_built_and_not_shared(tmp_path: Path) -> None:
    shared_build(
        tmp_path,
        """
const desktop = checkout('a');
mkdirSync(at + '/elsewhere');
symlinkSync(at + '/elsewhere', desktop + '/src/linked');
assert.equal(await up(desktop), 'built');
assert.equal(existsSync(shared), false);
""",
    )


def test_builds_that_cant_be_shared_still_build(tmp_path: Path) -> None:
    shared_build(
        tmp_path,
        """
writeFileSync(shared, 'a file where the folder goes');
assert.equal(await up(checkout('a')), 'built');
assert.equal(await up(checkout('b')), 'built');
""",
    )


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
