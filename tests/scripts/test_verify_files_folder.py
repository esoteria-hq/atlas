"""`up --files` takes only a stand-in home Spotlight indexes: Files finds files through Spotlight,
which never indexes a hidden folder, what is under one, or the system's temporary folders, so a run
over such a folder reads nothing (the 2026-11-03 pass lost a run to `.verify/…/files-home`)."""

import subprocess
from pathlib import Path


def test_a_stand_in_home_must_be_a_folder_spotlight_indexes_and_never_the_real_home() -> None:
    root = Path(__file__).resolve().parents[2]
    folder = (root / ".claude/skills/verify-atlas/stand-in-home.mjs").as_uri()
    script = f"""
import assert from 'node:assert/strict';
import {{standInRefusal}} from {folder!r};
const home = '/Users/dana';
assert.equal(standInRefusal('/Users/dana/atlas-verify-files-home', home), null);
assert.equal(standInRefusal('/Volumes/T7/files-home', home), null);
for (const hidden of [
  '/Users/dana/code/atlas/.verify/kept/files/files-home',
  '/Users/dana/code/atlas/.claude/worktrees/one/files-home',
  '/Users/dana/.files-home',
]) assert.match(standInRefusal(hidden, home), /hidden folder/);
for (const temporary of ['/private/tmp/files-home', '/tmp/files-home', '/var/folders/x/files-home'])
  assert.match(standInRefusal(temporary, home), /Spotlight/);
assert.match(standInRefusal(home, home), /own home/);
assert.match(standInRefusal('/Users', home), /own home/);
"""
    subprocess.run(["node", "--input-type=module", "-e", script], cwd=root, check=True)


def test_a_runs_engine_reads_files_only_from_its_stand_in_home() -> None:
    root = Path(__file__).resolve().parents[2]
    folder = (root / ".claude/skills/verify-atlas/stand-in-home.mjs").as_uri()
    script = f"""
import assert from 'node:assert/strict';
import {{filesSetting}} from {folder!r};
assert.equal(filesSetting('', undefined), 'files: false\\n');
assert.equal(
  filesSetting(
    'rep_name: Dana\\nfiles:\\n  home: /old\\n  downloads: off\\nvoice: x\\n',
    '/home/v/files-home',
  ),
  'rep_name: Dana\\nvoice: x\\nfiles:\\n  home: "/home/v/files-home"\\n',
);
assert.equal(filesSetting('files: false\\n', undefined), 'files: false\\n');
"""
    subprocess.run(["node", "--input-type=module", "-e", script], cwd=root, check=True)
