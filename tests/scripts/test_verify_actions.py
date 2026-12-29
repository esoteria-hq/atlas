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


ACTIONS = (Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas/actions.mjs").as_uri()
# A page whose target shows after `shows` ms, whose last change is as old as `stillFor()` says.
PAGE = f"""
import assert from 'node:assert/strict';
import {{ actionTimeout, namesOf, present }} from {ACTIONS!r};
const began = Date.now();
const since = () => Date.now() - began;
const tree = `- navigation "Atlas":
  - button "Home"
  - button "Needs you"
  - 'button "Vivek''s: plan"':
  - link "Home"`;
function pageWith({{ shows = Infinity, stillFor = since }}) {{
  return {{
    found: {{ async count() {{ return since() >= shows ? 1 : 0; }} }},
    async evaluateHandle() {{ return {{ async evaluate() {{ return stillFor(); }} }}; }},
    async waitForTimeout(ms) {{ await new Promise((done) => setTimeout(done, ms)); }},
    locator() {{ return {{ async ariaSnapshot() {{ return tree; }} }}; }},
  }};
}}
const fail = (words) => {{ throw new Error(words); }};
const look = (page, options = {{}}) =>
  present(page, page.found, {{ role: 'button', name: 'Hoem', fail, stillMs: 300, ...options }});
"""


def acts(script: str) -> None:
    checked = subprocess.run(
        ["node", "--input-type=module", "-e", PAGE + script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert checked.returncode == 0, checked.stderr


def test_a_target_missing_from_a_still_page_fails_soon_naming_what_is_there() -> None:
    acts("""
await assert.rejects(look(pageWith({})), (error) => {
  assert.match(error.message, /no button "Hoem"/);
  assert.match(error.message, /"Home", "Needs you", "Vivek's: plan"/);
  assert.match(error.message, /--timeout <ms> waits longer/);
  return true;
});
assert.ok(since() < 5000, `took ${since()} ms`);
""")


def test_a_target_that_comes_while_the_page_still_changes_is_waited_for() -> None:
    acts("""
await look(pageWith({ shows: 1200, stillFor: () => 0 }));
assert.ok(since() >= 1200);
""")


def test_a_timeout_given_is_waited_out_on_a_still_page() -> None:
    acts("""
await look(pageWith({ shows: 1200 }), { timeoutMs: 60000 });
await assert.rejects(look(pageWith({}), { timeoutMs: 200 }), /no button "Hoem"/);
""")


def test_the_names_shown_are_the_roles_own() -> None:
    acts("""
assert.deepEqual(namesOf(tree, 'link'), ['Home']);
assert.deepEqual(namesOf(tree, 'button'), ['Home', 'Needs you', "Vivek's: plan"]);
assert.deepEqual(namesOf(tree, 'tab'), []);
""")


def test_a_missing_target_says_where_it_looked_and_a_page_mid_reload_still_fails_plainly() -> None:
    acts("""
const page = pageWith({});
page.getByRole = () => ({ async ariaSnapshot() { throw new Error('Timeout'); } });
await assert.rejects(
  look(page, { flags: { in: 'navigation:Atlas', nth: '4' } }),
  { message: 'no button "Hoem" at --nth 4 in navigation:Atlas after 0 s' +
    ' (--timeout <ms> waits longer)' },
);
""")


def test_a_timeout_that_is_no_number_of_milliseconds_is_refused() -> None:
    acts("""
assert.equal(actionTimeout(undefined, fail), undefined);
assert.equal(actionTimeout('8000', fail), 8000);
for (const wrong of ['abc', '', '-1', 'Infinity'])
  assert.throws(() => actionTimeout(wrong, fail), /--timeout takes milliseconds/);
""")
