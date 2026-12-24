"""verify-atlas's record, media inspection, and publish: a recording shows each frame until the
window next changed, frames and audio-check inspect saved media directly, and publish takes only
a run's evidence and shows a picture inline and a video as a link."""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from tests.waits import HANG_GUARD

ROOT = Path(__file__).resolve().parents[2]
DRIVER = ROOT / ".claude/skills/verify-atlas/atlas-verify.mjs"
MEDIA = (ROOT / ".claude/skills/verify-atlas/media.mjs").as_uri()
RECORD = (ROOT / ".claude/skills/verify-atlas/record.mjs").as_uri()
PUBLISH = (ROOT / ".claude/skills/verify-atlas/publish.mjs").as_uri()


def _node(script: str) -> subprocess.CompletedProcess[str]:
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


def test_media_sampling_grid_and_volume_parsing() -> None:
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{
  defaultContactSheetPath,
  gridDimensions,
  parseVolumeDetect,
  sampleIndices,
  summarizeAudio,
}} from {MEDIA!r};

assert.deepEqual(sampleIndices(0, 9), []);
assert.deepEqual(sampleIndices(1, 9), [0]);
assert.deepEqual(sampleIndices(4, 9), [0, 1, 2, 3]);
assert.deepEqual(sampleIndices(100, 5), [0, 25, 50, 74, 99]);
assert.deepEqual(sampleIndices(50, 1), [0]);
assert.equal(sampleIndices(500, 99).length, 16);

assert.deepEqual(gridDimensions(1), {{ cols: 1, rows: 1 }});
assert.deepEqual(gridDimensions(2), {{ cols: 2, rows: 1 }});
assert.deepEqual(gridDimensions(4), {{ cols: 2, rows: 2 }});
assert.deepEqual(gridDimensions(6), {{ cols: 3, rows: 2 }});
assert.deepEqual(gridDimensions(9), {{ cols: 3, rows: 3 }});
assert.deepEqual(gridDimensions(6, 2), {{ cols: 2, rows: 3 }});

assert.equal(defaultContactSheetPath('/tmp/home/flow.mp4'), '/tmp/home/flow-frames.png');
assert.equal(defaultContactSheetPath('/tmp/home/flow.gif'), '/tmp/home/flow-frames.png');

assert.deepEqual(
  parseVolumeDetect(
    '[Parsed_volumedetect_0] mean_volume: -18.4 dB\\n'
    + '[Parsed_volumedetect_0] max_volume: -2.1 dB\\n',
  ),
  {{ meanVolumeDb: -18.4, maxVolumeDb: -2.1 }},
);
assert.deepEqual(
  parseVolumeDetect('mean_volume: -inf dB\\nmax_volume: -91.0 dB\\n'),
  {{ meanVolumeDb: null, maxVolumeDb: -91.0 }},
);
assert.deepEqual(parseVolumeDetect('nothing here'), {{ meanVolumeDb: null, maxVolumeDb: null }});

const probe = {{
  format: {{ format_name: 'wav', duration: '1.50' }},
  streams: [{{ codec_name: 'pcm_s16le', channels: 2, sample_rate: '44100', duration: '1.50' }}],
}};
const loud = summarizeAudio(probe, 'mean_volume: -14.2 dB\\nmax_volume: -0.0 dB\\n', 'call.wav');
assert.deepEqual(loud, {{
  path: 'call.wav',
  format: 'wav',
  codec: 'pcm_s16le',
  durationSeconds: 1.5,
  channels: 2,
  sampleRate: 44100,
  meanVolumeDb: -14.2,
  maxVolumeDb: 0,
  silent: false,
  clipped: true,
}});
const quiet = summarizeAudio(probe, 'mean_volume: -91.0 dB\\nmax_volume: -91.0 dB\\n', 'quiet.wav');
assert.equal(quiet.silent, true);
assert.equal(quiet.clipped, false);
assert.throws(() => summarizeAudio({{ streams: [] }}, '', 'video.mp4'), /no audio stream/);
""")
    assert checked.returncode == 0, checked.stderr


def _run_driver(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["node", str(DRIVER), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )


def _require_ffmpeg() -> None:
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        pytest.skip("ffmpeg and ffprobe are required for end-to-end media tests")


def test_frames_command_builds_contact_sheet_for_mp4_gif_and_single_frame(tmp_path: Path) -> None:
    _require_ffmpeg()
    mp4 = tmp_path / "flow.mp4"
    gif = tmp_path / "flow.gif"
    single = tmp_path / "one.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=10:duration=2",
            "-pix_fmt",
            "yuv420p",
            str(mp4),
        ],
        check=True,
        timeout=HANG_GUARD,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-vf", "fps=5", str(gif)],
        check=True,
        timeout=HANG_GUARD,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:d=0.1",
            "-frames:v",
            "1",
            "-pix_fmt",
            "yuv420p",
            str(single),
        ],
        check=True,
        timeout=HANG_GUARD,
    )

    mp4_res = _run_driver("frames", str(mp4), "--count", "6")
    assert mp4_res.returncode == 0, mp4_res.stderr
    mp4_sheet = tmp_path / "flow-frames.png"
    assert mp4_sheet.is_file()
    assert "6 frames (3x2)" in mp4_res.stdout

    custom_out = tmp_path / "gif-grid.png"
    gif_res = _run_driver("frames", str(gif), "--count", "4", "--out", str(custom_out))
    assert gif_res.returncode == 0, gif_res.stderr
    assert custom_out.is_file()
    assert "4 frames (2x2)" in gif_res.stdout

    one_res = _run_driver("frames", str(single))
    assert one_res.returncode == 0, one_res.stderr
    one_sheet = tmp_path / "one-frames.png"
    assert one_sheet.is_file()
    assert "1 frame (1x1)" in one_res.stdout

    missing = _run_driver("frames", str(tmp_path / "missing.mp4"))
    assert missing.returncode != 0
    assert "doesn't exist" in missing.stderr

    wrong_ext = tmp_path / "note.txt"
    wrong_ext.write_text("hello")
    bad = _run_driver("frames", str(wrong_ext))
    assert bad.returncode != 0
    assert "isn't a video" in bad.stderr

    bad_count = _run_driver("frames", str(mp4), "--count", "0")
    assert bad_count.returncode != 0
    assert "--count needs a positive whole number" in bad_count.stderr


def test_audio_check_command_reports_tone_silence_and_rejects_video_without_audio(
    tmp_path: Path,
) -> None:
    _require_ffmpeg()
    tone = tmp_path / "tone.wav"
    silent = tmp_path / "silent.wav"
    video_only = tmp_path / "mute.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100:duration=1",
            "-ac",
            "2",
            str(tone),
        ],
        check=True,
        timeout=HANG_GUARD,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=mono",
            "-t",
            "1",
            str(silent),
        ],
        check=True,
        timeout=HANG_GUARD,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=160x120:d=0.5",
            "-pix_fmt",
            "yuv420p",
            str(video_only),
        ],
        check=True,
        timeout=HANG_GUARD,
    )

    tone_res = _run_driver("audio-check", str(tone))
    assert tone_res.returncode == 0, tone_res.stderr
    tone_data = json.loads(tone_res.stdout)
    assert tone_data["channels"] == 2
    assert tone_data["sampleRate"] == 44100
    assert tone_data["durationSeconds"] == pytest.approx(1.0, abs=0.1)
    assert tone_data["silent"] is False
    assert tone_data["maxVolumeDb"] > -30

    silent_res = _run_driver("audio-check", str(silent))
    assert silent_res.returncode == 0, silent_res.stderr
    silent_data = json.loads(silent_res.stdout)
    assert silent_data["channels"] == 1
    assert silent_data["silent"] is True

    mute_res = _run_driver("audio-check", str(video_only))
    assert mute_res.returncode != 0
    assert "no audio stream" in mute_res.stderr

    missing = _run_driver("audio-check", str(tmp_path / "missing.wav"))
    assert missing.returncode != 0
    assert "doesn't exist" in missing.stderr
