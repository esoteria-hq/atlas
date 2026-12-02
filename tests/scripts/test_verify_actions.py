"""Verify driver UI actions keep their Undo in one page attachment and use an exact name."""

import subprocess
from pathlib import Path

from tests.waits import HANG_GUARD


def test_action_undo_uses_the_named_button_and_rejects_an_existing_undo() -> None:
    module = (
        Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas/actions.mjs"
    ).as_uri()
    script = f"""
import assert from 'node:assert/strict';
import {{ undoAfter }} from {module!r};
const events = [];
let visible = false;
const page = {{
  getByRole(role, options) {{
    assert.equal(role, 'button');
    assert.deepEqual(options, {{name: 'Undo: Deleted QA routine', exact: true}});
    return {{
      async isVisible() {{ return visible; }},
      async click() {{ events.push('undo'); }}
    }};
  }}
}};
await undoAfter(page, async () => {{ events.push('delete'); }}, 'Undo: Deleted QA routine');
assert.deepEqual(events, ['delete', 'undo']);
visible = true;
await assert.rejects(
  () => undoAfter(page, async () => {{ events.push('wrong action'); }}, 'Undo: Deleted QA routine'),
  /already visible/
);
assert.deepEqual(events, ['delete', 'undo']);
"""
    checked = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert checked.returncode == 0, checked.stderr


def test_select_requires_an_explicit_role_and_name() -> None:
    driver = Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas/atlas-verify.mjs"
    checked = subprocess.run(
        ["node", str(driver), "select"], capture_output=True, text=True, timeout=HANG_GUARD
    )
    assert checked.returncode == 1
    assert "select needs <role> <name>" in checked.stderr


def test_label_target_preserves_exact_scope_and_nth() -> None:
    module = (
        Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas/actions.mjs"
    ).as_uri()
    script = f"""
import assert from 'node:assert/strict';
import {{ actionTarget }} from {module!r};
const calls = [];
const input = {{ nth(n) {{ calls.push(['nth',n]); return this; }} }};
const form = {{
  getByLabel(name, options) {{ calls.push(['label',name,options]); return input; }},
  getByRole() {{ assert.fail('datetime input has no implicit role'); }}
}};
const page = {{ getByRole(role, options) {{ calls.push(['scope',role,options]); return form; }} }};
assert.equal(actionTarget(page,'textbox','Starts',
  {{label:true, exact:true, in:'form:New meeting', nth:'0'}}, assert.fail), input);
assert.deepEqual(calls, [
  ['scope','form',{{name:'New meeting',exact:true}}],
  ['label','Starts',{{exact:true}}], ['nth',0]
]);
"""
    checked = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert checked.returncode == 0, checked.stderr


def test_say_carries_the_expected_front_app_to_the_verify_bridge() -> None:
    module = (
        Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas/actions.mjs"
    ).as_uri()
    script = f"""
import assert from 'node:assert/strict';
import {{ sayToWindow }} from {module!r};
const calls = [];
globalThis.window = {{ atlas: {{ verify: {{
  async say(...args) {{ calls.push(args); return {{went:'press'}}; }}
}} }} }};
const page = {{ async evaluate(fn, args) {{ return fn(args); }} }};
await sayToWindow(page, 'What is here?', 'Google Chrome');
await sayToWindow(page, 'Open home');
assert.deepEqual(calls, [
  ['What is here?', 'Google Chrome'], ['Open home', undefined]
]);
"""
    checked = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert checked.returncode == 0, checked.stderr


def test_a_right_click_presses_the_secondary_button_and_a_click_the_main_one() -> None:
    module = (
        Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas/actions.mjs"
    ).as_uri()
    script = f"""
import assert from 'node:assert/strict';
import {{ clickTarget }} from {module!r};
const pressed = [];
const found = {{ async click(options) {{ pressed.push(options ?? 'main'); }} }};
await clickTarget(found, {{ right: false }});
await clickTarget(found, {{ right: true }});
assert.deepEqual(pressed, ['main', {{ button: 'right' }}]);
"""
    checked = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert checked.returncode == 0, checked.stderr
