"""Live judgment keeps its key and provenance; scripted verification cannot use that key."""

import subprocess
from pathlib import Path

from tests.waits import HANG_GUARD


def test_fixture_modes_isolate_model_credentials_and_report_their_actual_provenance() -> None:
    root = Path(__file__).resolve().parents[2]
    modes = (root / ".claude/skills/verify-atlas/fixture-modes.mjs").as_uri()
    script = f"""
import assert from 'node:assert/strict';
import {{configuredModelKey,fixtureEnvironment,fixtureLabel}} from {modes!r};
import {{fixtureWaitMs,productivityFixture}} from {modes!r};
const supplied = {{OPENAI_API_KEY:'synthetic-test-key',DEEPSEEK_API_KEY:'synthetic-deepseek',
  MOONSHOT_API_KEY:'synthetic-kimi',ATLAS_HOME:'isolated'}};
for (const name of ['productivity','hosted-mcp']) {{
  const scripted = fixtureEnvironment(name,supplied);
  assert.equal(scripted.OPENAI_API_KEY,undefined);
  assert.equal(scripted.DEEPSEEK_API_KEY,undefined);
  assert.equal(scripted.MOONSHOT_API_KEY,undefined);
  assert.match(fixtureLabel(name),/scripted.*no live-model judgment/);
}}
assert.equal(supplied.OPENAI_API_KEY,'synthetic-test-key','caller environment is unchanged');
assert.equal(fixtureEnvironment('live-productivity',supplied).OPENAI_API_KEY,supplied.OPENAI_API_KEY);
assert.throws(()=>fixtureEnvironment('live-productivity',{{}}),/requires OPENAI_API_KEY/);
assert.equal(fixtureEnvironment(undefined,supplied).OPENAI_API_KEY,supplied.OPENAI_API_KEY);
const openaiOnly = {{OPENAI_API_KEY:'k'}};
assert.throws(()=>fixtureEnvironment('live-productivity',openaiOnly,'DEEPSEEK_API_KEY'),
  /requires DEEPSEEK_API_KEY/);
const models = 'llm:\\n  model: deepseek-flash\\n  apis:\\n    gpt-6-luna: openai\\n'
  + '    deepseek-flash: deepseek\\n  compress_at_tokens:\\n    deepseek-flash: 600000\\n';
assert.equal(configuredModelKey(models),'DEEPSEEK_API_KEY');
const luna = models.replace('model: deepseek-flash','model: gpt-6-luna');
assert.equal(configuredModelKey(luna),'OPENAI_API_KEY');
assert.match(fixtureLabel('live-productivity'),/live model; synthetic providers/);
assert.equal(fixtureLabel('live-productivity').includes('scripted'),false);
assert.equal(productivityFixture('live-productivity'),true);
assert.equal(productivityFixture('live-first-look'),true);
assert.match(fixtureLabel('live-first-look'),/live model; synthetic providers/);
assert.equal(productivityFixture('hosted-mcp'),false);
assert.ok(fixtureWaitMs('live-productivity')>=120000);
assert.equal(fixtureEnvironment('live-crm',supplied).DEEPSEEK_API_KEY,supplied.DEEPSEEK_API_KEY);
assert.throws(()=>fixtureEnvironment('live-crm',{{}}),/live-crm fixture requires/);
assert.match(fixtureLabel('live-crm'),/live model; synthetic providers/);
assert.equal(productivityFixture('live-crm'),false);
"""
    checked = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert checked.returncode == 0, checked.stderr


def test_live_fixture_does_not_settle_before_its_actual_connection_admission() -> None:
    root = Path(__file__).resolve().parents[2]
    module = (root / ".claude/skills/verify-atlas/fixture-settled.mjs").as_uri()
    script = f"""
import assert from 'node:assert/strict';
import {{fixtureSettled}} from {module!r};
let queued = 1;
globalThis.fetch = async (_url,options) => {{
  assert.equal(options.headers.Authorization,'Bearer dev');
  return {{ok:true,async json() {{return {{connections:queued,observations:0}};}}}};
}};
const rpc = async (_port,method)=>method==='source.list'?{{connections:[]}}:{{tasks:[]}};
const run = {{fixture:'live-productivity',enginePort:123}};
assert.equal(await fixtureSettled(run,rpc),false);
queued=0;
assert.equal(await fixtureSettled(run,rpc),true);
"""
    checked = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert checked.returncode == 0, checked.stderr


def test_up_fills_missing_model_keys_from_the_developers_key_file() -> None:
    root = Path(__file__).resolve().parents[2]
    modes = (root / ".claude/skills/verify-atlas/fixture-modes.mjs").as_uri()
    script = f"""
import assert from 'node:assert/strict';
import {{keyFileEnvironment}} from {modes!r};
const file = [
  '# the developer keys',
  'export DEEPSEEK_API_KEY="from-file"',
  "OPENAI_API_KEY='file-openai'",
  'GOOGLE_OAUTH_CLIENT_ID=client-from-file',
  'DEEPSEEK_API_KEY=later-line',
  '',
].join('\\n');
const shell = {{OPENAI_API_KEY:'from-shell',ATLAS_HOME:'isolated'}};
const plain = keyFileEnvironment(shell,file,{{accounts:false}});
assert.equal(plain.environment.DEEPSEEK_API_KEY,'later-line','filled, the last line winning');
assert.equal(plain.environment.OPENAI_API_KEY,'from-shell','the shell wins over the file');
assert.equal(plain.environment.GOOGLE_OAUTH_CLIENT_ID,undefined,'accounts only when kept');
assert.deepEqual(plain.loaded,['DEEPSEEK_API_KEY']);
assert.equal(shell.DEEPSEEK_API_KEY,undefined,'caller environment is unchanged');
const kept = keyFileEnvironment(shell,file,{{accounts:true}});
assert.equal(kept.environment.GOOGLE_OAUTH_CLIENT_ID,'client-from-file');
assert.deepEqual(kept.loaded,['DEEPSEEK_API_KEY','GOOGLE_OAUTH_CLIENT_ID']);
assert.deepEqual(keyFileEnvironment(shell,undefined,{{accounts:true}}).loaded,[]);
"""
    checked = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert checked.returncode == 0, checked.stderr
