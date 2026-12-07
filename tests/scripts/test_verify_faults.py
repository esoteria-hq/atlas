"""verify-atlas's fault switches (`faults.mjs`): what each does to the window's socket or the app's
calls, that `off` undoes it, and that a kept profile takes none."""

import subprocess
from pathlib import Path

from tests.waits import HANG_GUARD

MODULE = (Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas/faults.mjs").as_uri()
SCENES = MODULE.replace("faults.mjs", "update-states.mjs")


def _node(script: str) -> None:
    checked = subprocess.run(
        ["node", "--input-type=module", "-e", f"import * as faults from {MODULE!r};\n{script}"],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert checked.returncode == 0, checked.stderr


WINDOW = """
import assert from 'node:assert/strict';
const sent = [];
const timers = [];
class WebSocket { send(data) { sent.push(JSON.parse(data)); } }
const win = { WebSocket, setTimeout: (fn, ms) => timers.push([fn, ms]) };
const socket = new WebSocket();
const frame = (method, params) => JSON.stringify({ jsonrpc: '2.0', id: 1, method, params });
"""


def test_refuse_stop_sends_each_stop_for_a_chat_the_engine_does_not_know() -> None:
    _node(
        WINDOW
        + """
assert.deepEqual(faults.windowFault({ name: 'refuse-stop' }, win), ['refuse-stop']);
socket.send(frame('session.interrupt', { session_id: 's1', request_key: 'k' }));
socket.send(frame('session.send', { session_id: 's1' }));
assert.deepEqual(sent.map((f) => [f.method, f.params.session_id, f.params.request_key]), [
  ['session.interrupt', 'verify-fault-unknown-chat', 'k'],
  ['session.send', 's1', undefined],
]);
faults.windowFault({ name: 'off' }, win);
socket.send(frame('session.interrupt', { session_id: 's1' }));
assert.equal(sent.at(-1).params.session_id, 's1');
"""
    )


def test_late_holds_only_its_method_then_lets_it_through() -> None:
    _node(
        WINDOW
        + """
faults.windowFault({ name: 'late', method: 'approval.decide', seconds: 40 }, win);
socket.send(frame('approval.decide', { approval_id: 'c1' }));
socket.send(frame('approval.list', {}));
assert.deepEqual(sent.map((f) => f.method), ['approval.list']);
assert.equal(timers.length, 1);
assert.equal(timers[0][1], 40000);
timers[0][0]();
assert.deepEqual(sent.map((f) => f.method), ['approval.list', 'approval.decide']);
faults.windowFault({ name: 'off' }, win);
socket.send(frame('approval.decide', { approval_id: 'c2' }));
assert.equal(sent.at(-1).params.approval_id, 'c2');
assert.equal(timers.length, 1);
"""
    )


SOCKETS = """
import assert from 'node:assert/strict';
const timers = [];
const heard = [];
class WebSocket {
  constructor(name) { this.name = name; this.sent = []; this.closed = false; }
  send(data) { this.sent.push(JSON.parse(data).method); }
  close() { this.closed = true; }
}
const win = {
  WebSocket,
  setTimeout: (fn, ms) => timers.push([fn, ms]),
  dispatchEvent: (event) => heard.push(event.type),
};
const old = new WebSocket('old');
const now = new WebSocket('new');
const frame = (method) => JSON.stringify({ jsonrpc: '2.0', id: 1, method, params: {} });
"""


def test_stray_sends_its_method_late_on_the_socket_open_then() -> None:
    _node(
        SOCKETS
        + """
faults.windowFault({ name: 'stray', method: 'routine.save', seconds: 20 }, win);
old.send(frame('routine.save'));
now.send(frame('request.status'));
assert.deepEqual([old.sent, now.sent], [[], ['request.status']]);
assert.equal(timers[0][1], 20000);
timers[0][0]();
assert.deepEqual([old.sent, now.sent], [[], ['request.status', 'routine.save']]);
"""
    )


def test_drop_closes_the_socket_at_the_check_it_starts_and_then_lets_frames_through() -> None:
    _node(
        SOCKETS
        + """
faults.windowFault({ name: 'drop' }, win);
assert.deepEqual(heard, ['online']);
old.send(frame('ping'));
assert.deepEqual([old.closed, old.sent], [true, []]);
now.send(frame('session.events.since'));
assert.deepEqual([now.closed, now.sent], [false, ['session.events.since']]);
"""
    )


def test_an_app_call_fails_until_off_gives_it_back() -> None:
    _node(
        """
import assert from 'node:assert/strict';
const own = async () => 'made';
const ipcMain = { _invokeHandlers: new Map([['atlas:passkey-create', own]]) };
const change = { name: 'passkey-fails', channel: 'atlas:passkey-create', words: 'verify fault' };
assert.deepEqual(faults.appFault(change, ipcMain), ['atlas:passkey-create']);
await assert.rejects(ipcMain._invokeHandlers.get('atlas:passkey-create')(), /verify fault/);
faults.appFault(change, ipcMain);  // armed twice, it still keeps the app's own
faults.appFault({ name: 'off' }, ipcMain);
assert.equal(ipcMain._invokeHandlers.get('atlas:passkey-create'), own);
assert.throws(
  () => faults.appFault({ ...change, channel: 'atlas:nothing' }, ipcMain),
  /no handler on atlas:nothing/,
);
"""
    )


def test_a_kept_profile_takes_no_fault() -> None:
    _node(
        """
import assert from 'node:assert/strict';
assert.match(faults.faultRefusal({ kept: 'dev' }), /never a kept profile/);
assert.equal(faults.faultRefusal({ id: 'run' }), null);
let said = null;
await assert.rejects(
  faults.fault({
    state: { kept: 'dev' },
    args: ['refuse-stop'],
    fail: (words) => { said = words; throw new Error(words); },
  }),
);
assert.match(said, /never a kept profile/);
"""
    )


def test_update_off_asks_through_the_window_showing_atlass_page() -> None:
    _node(
        f"import {{ appUpdateScene, UPDATE_SCENES }} from {SCENES!r};"
        + """
import assert from 'node:assert/strict';
const page = { url: 'file:///opt/Atlas/resources/app.asar/out/renderer/index.html', parent: null };
const other = { url: 'data:text/html,Atlas%20couldn%27t%20start', parent: null };
const window = (frame) => ({ webContents: { mainFrame: frame, send: () => {} } });
const require = () => ({
  app: { getVersion: () => '0.1.11' },
  BrowserWindow: { getAllWindows: () => [window(other), window(page)] },
});
const own = async (event) => {
  if (event.senderFrame !== page) throw new Error('answers only Atlas own page');
  return { phase: 'idle' };
};
const ipcMain = { _invokeHandlers: new Map([['atlas:update-state', own]]) };
await appUpdateScene({ state: UPDATE_SCENES.ready }, ipcMain, require);
assert.equal(await appUpdateScene({ state: null }, ipcMain, require), 'idle');
"""
    )


def test_update_off_gives_the_channel_back_and_shows_the_apps_own_state() -> None:
    _node(
        f"import {{ appUpdateScene, UPDATE_SCENES }} from {SCENES!r};"
        + """
import assert from 'node:assert/strict';
const frame = { url: 'file:///atlas/desktop/out/renderer/index.html', parent: null };
const pushed = [];
const contents = { mainFrame: frame, send: (channel, s) => pushed.push([channel, s.phase]) };
const require = () => ({
  app: { getVersion: () => '0.1.11' },
  BrowserWindow: { getAllWindows: () => [{ webContents: contents }] },
});
const own = async (event) => {
  if (event.senderFrame !== frame) throw new Error('answers only Atlas own page');
  return { phase: 'idle' };
};
const ipcMain = { _invokeHandlers: new Map([['atlas:update-state', own]]) };
assert.equal(await appUpdateScene({ state: UPDATE_SCENES.ready }, ipcMain, require), 'ready');
assert.equal(await appUpdateScene({ state: null }, ipcMain, require), 'idle');
assert.equal(ipcMain._invokeHandlers.get('atlas:update-state'), own);
assert.deepEqual(pushed, [['atlas:update-state', 'ready'], ['atlas:update-state', 'idle']]);
"""
    )
