"""How the driver reaches a page of the run's app (`app-page.mjs`): while the app is starting or
reopening on its DevTools port it keeps trying until the command's timeout, then names why;
anything else fails at once."""

import subprocess
from pathlib import Path

from tests.waits import HANG_GUARD

MODULE = (Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas/app-page.mjs").as_uri()

# A clock that moves only when the driver pauses, and an app whose connections a test scripts.
FAKES = """
import assert from 'node:assert/strict';
let clock = 0;
const now = () => clock;
const pause = async (ms) => { clock += ms; };
const refused = () => new Error('browserType.connectOverCDP: connect ECONNREFUSED 127.0.0.1:53370');
const main = { url: () => 'file:///x/out/renderer/index.html' };
const browserWith = (pages) => {
  const browser = { closed: false, contexts: () => [{ pages: () => pages }] };
  browser.close = async () => { browser.closed = true; };
  return browser;
};
const findMain = (browser) => browser.contexts().flatMap((c) => c.pages()).find((p) => p === main);
const missing = "the main window isn't open; run doctor";
const looking = { find: findMain, missing, timeoutMs: 15000, now, pause };
"""


def _node(script: str) -> None:
    checked = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            f"import {{ openAppPage }} from {MODULE!r};\n{FAKES}\n{script}",
        ],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert checked.returncode == 0, checked.stderr


def test_an_app_that_refuses_twice_then_comes_up_is_reached() -> None:
    _node("""
let tries = 0;
const connect = async () => {
  tries += 1;
  if (tries <= 2) throw refused();
  return browserWith([main]);
};
const { page } = await openAppPage({ connect, ...looking });
assert.equal(page, main);
assert.equal(tries, 3);
""")


def test_an_app_that_never_comes_up_fails_after_the_timeout_naming_the_reason() -> None:
    _node("""
let tries = 0;
const connect = async () => { tries += 1; throw refused(); };
await assert.rejects(
  openAppPage({ connect, ...looking }),
  /ECONNREFUSED 127\\.0\\.0\\.1:53370/,
);
assert.ok(clock >= 15000, `gave up at ${clock} ms, before the timeout`);
assert.ok(tries > 2, `tried only ${tries} times`);
""")


def test_an_error_that_is_not_the_app_starting_fails_at_once() -> None:
    _node("""
let tries = 0;
const connect = async () => {
  tries += 1;
  throw new Error('Unexpected status 400 when connecting');
};
await assert.rejects(
  openAppPage({ connect, ...looking }),
  /Unexpected status 400/,
);
assert.equal(tries, 1);
assert.equal(clock, 0);
""")


def test_a_main_window_absent_at_first_look_is_found_once_it_opens() -> None:
    _node("""
const first = browserWith([]);
const browsers = [first, browserWith([main])];
const { page, browser } = await openAppPage({ connect: async () => browsers.shift(), ...looking });
assert.equal(page, main);
assert.equal(first.closed, true, 'the look that found no window leaves no connection open');
assert.equal(browser.closed, false);
""")


def test_a_main_window_that_never_opens_fails_after_the_timeout_saying_so() -> None:
    _node("""
await assert.rejects(
  openAppPage({ connect: async () => browserWith([]), ...looking }),
  { message: missing },
);
assert.ok(clock >= 15000);
""")
