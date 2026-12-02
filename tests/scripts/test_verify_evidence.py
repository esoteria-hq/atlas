"""verify-atlas's record and publish: a recording shows each frame until the window next changed,
and publish takes only a run's evidence and shows a picture inline and a video as a link."""

import shutil
import subprocess
import tempfile
from pathlib import Path

from tests.waits import HANG_GUARD

ROOT = Path(__file__).resolve().parents[2]
RECORD = (ROOT / ".claude/skills/verify-atlas/record.mjs").as_uri()
PUBLISH = (ROOT / ".claude/skills/verify-atlas/publish.mjs").as_uri()


def _node(script: str) -> subprocess.CompletedProcess[str]:
    # A PATH holding node alone: no `gh`, so a publish that ought to refuse never reaches GitHub.
    node = shutil.which("node")
    assert node, "the verify-atlas tests need node"
    with tempfile.TemporaryDirectory() as only_node:
        (Path(only_node) / "node").symlink_to(node)
        return subprocess.run(
            ["node", "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
            timeout=HANG_GUARD,
            env={"PATH": only_node},
        )


def test_each_tick_shows_the_latest_frame_so_the_clip_lasts_as_long_as_the_recording() -> None:
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ timeline }} from {RECORD!r};
const frames = [
  {{ file: 'a.jpg', time: 10 }}, {{ file: 'b.jpg', time: 10.25 }}, {{ file: 'c.jpg', time: 10.3 }},
];
const shown = ['a.jpg', 'a.jpg', 'a.jpg', 'c.jpg', 'c.jpg', 'c.jpg'];
assert.deepEqual(timeline(frames, 10.6, 10), shown);
assert.deepEqual(timeline([], 3, 10), []);
assert.deepEqual(timeline([{{ file: 'a.jpg', time: 5 }}], 5, 10), ['a.jpg']);
""")
    assert checked.returncode == 0, checked.stderr


def test_publish_places_a_runs_evidence_under_its_run_id_on_the_mac_or_in_linux() -> None:
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ placeOf }} from {PUBLISH!r};
assert.equal(placeOf('.verify/2026-11-18-1/evidence/home/a.png'), '2026-11-18-1/home/a.png');
assert.equal(placeOf('.verify/linux/2026-11-18-2/evidence/a.gif'), '2026-11-18-2/a.gif');
assert.equal(placeOf('/x/repo/.verify/r/evidence/b.mp4'), 'r/b.mp4');
assert.equal(placeOf('desktop/out/shot.png'), null);
assert.equal(placeOf('.verify/r/logs/engine.log'), null);
""")
    assert checked.returncode == 0, checked.stderr


def test_publish_shows_a_picture_inline_and_a_video_as_a_link() -> None:
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ markdownFor }} from {PUBLISH!r};
const raw = 'https://github.com/o/r/raw/abc/run/a';
assert.equal(markdownFor('o/r', 'abc', 'run/a.png'), `![run/a.png](${{raw}}.png)`);
assert.equal(markdownFor('o/r', 'abc', 'run/a.gif'), `![run/a.gif](${{raw}}.gif)`);
assert.equal(markdownFor('o/r', 'abc', 'run/a.mp4'), `[run/a.mp4 (video)](${{raw}}.mp4)`);
""")
    assert checked.returncode == 0, checked.stderr


def test_publish_refuses_a_file_outside_a_runs_evidence_or_a_link_out_of_it(tmp_path: Path) -> None:
    evidence = tmp_path / ".verify/r/evidence"
    evidence.mkdir(parents=True)
    secret = tmp_path / "keys.png"
    secret.write_bytes(b"secret")
    (evidence / "k.png").symlink_to(secret)
    (tmp_path / "shot.png").write_bytes(b"png")
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ publish }} from {PUBLISH!r};
const fail = (message) => {{ throw new Error(message); }};
const root = {str(tmp_path)!r};
assert.throws(() => publish([root + '/shot.png'], {{ fail, root }}), /isn't a run's evidence/);
const link = root + '/.verify/r/evidence/k.png';
assert.throws(() => publish([link], {{ fail, root }}), /isn't a run's evidence/);
""")
    assert checked.returncode == 0, checked.stderr


def test_a_recording_keeps_every_whole_frame_line_even_when_the_worker_died_mid_line(
    tmp_path: Path,
) -> None:
    (tmp_path / "frames.jsonl").write_text(
        '{"file": "f000000.jpg", "time": 1}\n{"file": "f000001.jpg", "time": 2}\n{"file": "f0'
    )
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ readFrames }} from {RECORD!r};
assert.deepEqual(readFrames({str(tmp_path)!r}).map((f) => f.file), ['f000000.jpg', 'f000001.jpg']);
assert.deepEqual(readFrames({str(tmp_path / "missing")!r}), []);
""")
    assert checked.returncode == 0, checked.stderr
