"""verify-atlas's explore: Bombadil drives only a throwaway scripted run on Linux, only on the main
window, and its trace is summed up by rule, by step and by what memory came back down to."""

import asyncio
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import httpx2

from atlas import paths
from tests.waits import HANG_GUARD

ROOT = Path(__file__).resolve().parents[2]
DESKTOP_PACKAGE = (ROOT / "desktop/package.json").as_uri()
WINDOW = (ROOT / ".claude/skills/verify-atlas/explore-window.mjs").as_uri()
EXPLORE = (ROOT / ".claude/skills/verify-atlas/explore-run.mjs").as_uri()


def _node(script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )


def test_explore_runs_only_on_a_throwaway_scripted_run_on_linux() -> None:
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ exploreRefusal }} from {EXPLORE!r};
const scripted = {{ fixture: 'productivity' }};
assert.equal(exploreRefusal(scripted, 'linux'), null);
assert.equal(exploreRefusal({{ fixture: 'hosted-mcp' }}, 'linux'), null);
assert.match(exploreRefusal(scripted, 'darwin'), /Linux/);
assert.match(exploreRefusal({{}}, 'linux'), /scripted fixture/);
assert.match(exploreRefusal({{ fixture: 'live-productivity' }}, 'linux'), /scripted fixture/);
assert.match(exploreRefusal({{ ...scripted, kept: 'mine' }}, 'linux'), /kept/);
""")
    assert checked.returncode == 0, checked.stderr


def _state(
    at: float, action: object, dom: int, heap_mb: float, violations: list[str]
) -> dict[str, object]:
    return {
        "timestamp": int(at * 1_000_000),
        "action": action,
        "state": {
            "screenshot": f"/shots/{int(at)}.jpeg",
            "resources": {
                "dom_nodes": dom,
                "js_event_listeners": dom // 2,
                "js_heap_used": int(heap_mb * 1_000_000),
            },
        },
        "violations": [{"name": name} for name in violations],
    }


def test_a_trace_is_summed_up_by_rule_step_and_the_memory_it_came_back_to() -> None:
    click = {"Click": {"fingerprint": {}, "point": {"x": 1, "y": 2}}}
    states = [
        _state(0, None, 1000, 20, []),
        _state(10, click, 9000, 300, []),
        _state(30, "Wait", 1200, 22, ["cardsCarryTheirTag"]),
        _state(70, "Reload", 5000, 90, ["cardsCarryTheirTag", "noToolNamesShown"]),
        _state(100, click, 1500, 25, []),
        _state(130, "Wait", 8000, 200, []),
    ]
    lines = "\n".join(json.dumps(state) for state in states)
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ summarize }} from {EXPLORE!r};
const summary = summarize({lines!r});
assert.equal(summary.states, 6);
assert.equal(summary.minutes, 2.2);
assert.deepEqual(summary.actions, {{ Click: 2, Wait: 2, Reload: 1 }});
assert.deepEqual(summary.broken, [
  {{ rule: 'cardsCarryTheirTag', states: 2, firstAt: 30, screenshot: '/shots/30.jpeg' }},
  {{ rule: 'noToolNamesShown', states: 1, firstAt: 70, screenshot: '/shots/70.jpeg' }},
]);
// The lowest each minute reached: what was left once garbage was collected, first and last minute.
assert.deepEqual(summary.floor, {{
  first: {{ minute: 0, domNodes: 1000, listeners: 500, heapMb: 20 }},
  last: {{ minute: 2, domNodes: 8000, listeners: 4000, heapMb: 200 }},
}});
""")
    assert checked.returncode == 0, checked.stderr


def test_leak_problems_fail_only_on_multi_minute_sustained_floor_growth() -> None:
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ leakProblems }} from {EXPLORE!r};
const shortRun = {{
  floor: {{
    first: {{ minute: 0, domNodes: 1000, listeners: 500, heapMb: 20 }},
    last: {{ minute: 2, domNodes: 9000, listeners: 5000, heapMb: 300 }},
  }},
}};
assert.deepEqual(leakProblems(shortRun), []);
const steadyRun = {{
  floor: {{
    first: {{ minute: 0, domNodes: 1000, listeners: 500, heapMb: 40 }},
    last: {{ minute: 10, domNodes: 1400, listeners: 600, heapMb: 55 }},
  }},
}};
assert.deepEqual(leakProblems(steadyRun), []);
const leakyRun = {{
  floor: {{
    first: {{ minute: 0, domNodes: 1000, listeners: 500, heapMb: 40 }},
    last: {{ minute: 10, domNodes: 6000, listeners: 3000, heapMb: 220 }},
  }},
}};
const leaks = leakProblems(leakyRun);
assert.equal(leaks.length, 3);
assert.match(leaks[0], /memory floor grew by 180 MB/);
assert.match(leaks[1], /page element floor grew by 5000/);
assert.match(leaks[2], /listener floor grew by 2500/);
""")
    assert checked.returncode == 0, checked.stderr


def test_explore_case_requires_the_seeded_scripted_productivity_fixture() -> None:
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ caseRefusal }} from {EXPLORE!r};
const scripted = {{ fixture: 'productivity' }};
assert.equal(caseRefusal(scripted, 'linux', 'chats'), null);
assert.match(caseRefusal(scripted, 'linux', '../elsewhere'), /case/);
assert.match(caseRefusal({{ fixture: 'live-productivity' }}, 'linux', 'approvals'), /scripted/);
assert.match(caseRefusal({{ fixture: 'two-macs' }}, 'linux', 'routines'), /productivity/);
assert.match(caseRefusal({{ ...scripted, kept: 'mine' }}, 'linux', 'chats'), /kept/);
assert.match(caseRefusal(scripted, 'darwin', 'routines'), /Linux/);
""")
    assert checked.returncode == 0, checked.stderr


def test_reproduction_replaces_random_moves_and_rejects_mixed_modes() -> None:
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ testOptions }} from {EXPLORE!r};
assert.deepEqual(testOptions({{}}), ['--time-limit', '10m', '--exit-on-violation']);
assert.deepEqual(testOptions({{ reproduce: 'prior.bin' }}), ['--reproduce', 'prior.bin']);
assert.throws(() => testOptions({{ reproduce: 'trace', 'time-limit': '1m' }}), /together/);
assert.throws(() => testOptions({{ 'time-limit': '0s' }}), /time-limit/);
""")
    assert checked.returncode == 0, checked.stderr


def test_exploration_reports_visits_and_returns_to_each_screen() -> None:
    states: list[dict[str, object]] = []
    for i, area in enumerate(["Home", "Home", "Routines", "Chat", "Routines"]):
        row = _state(i, "Wait", 20, 1, [])
        row["snapshots"] = [{"name": "area", "value": area}]
        states.append(row)
    lines = "\n".join(json.dumps(state) for state in states)
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ summarize }} from {EXPLORE!r};
assert.deepEqual(summarize({lines!r}).visits, {{Home: 1, Routines: 2, Chat: 1}});
""")
    assert checked.returncode == 0, checked.stderr


def test_only_the_same_replayed_violation_produces_a_portable_regression() -> None:
    first = _state(0, None, 1000, 20, [])
    broken = _state(1, "Wait", 1200, 22, ["cardsCarryTheirTag"])
    broken["snapshots"] = [{"name": "area", "value": "Home"}]
    lines = "\n".join(json.dumps(state) for state in [first, broken])
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ regression, summarize }} from {EXPLORE!r};
const trace = {lines!r};
const replay = summarize(trace);
assert.equal(regression(trace, summarize(trace.replace('cardsCarryTheirTag', 'other'))), null);
assert.equal(regression(trace, {{ ...replay, broken: [] }}), null);
const rows = regression(trace, replay).trim().split('\\n').map(JSON.parse);
assert.deepEqual(rows.map(row => row.action), [null, 'Wait']);
assert.deepEqual(rows[1].snapshots, []);
assert.equal(rows[1].violations[0].name, 'cardsCarryTheirTag');
assert.equal(rows[1].state.screenshot, '');
""")
    assert checked.returncode == 0, checked.stderr


def test_suite_replays_a_failure_in_a_fresh_profile_and_keeps_the_failure(tmp_path: Path) -> None:
    driver = tmp_path / "driver"
    calls = tmp_path / "calls"
    driver.write_text(
        """#!/bin/sh
echo "$*" >> "$CALLS"
if [ "$1 $2" = "explore --time-limit" ]; then
  echo 'trace: failed.bin'
  exit 2
fi
"""
    )
    driver.chmod(0o755)
    result = subprocess.run(
        ["infra/verify-linux/explore.sh", "suite"],
        cwd=ROOT,
        env={**os.environ, "V": str(driver), "CALLS": str(calls), "EXPLORE_TIME": "1m"},
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert result.returncode == 2, result.stderr
    steps = calls.read_text().splitlines()
    for case in ("approvals", "chats", "routines"):
        assert f"explore-case {case}" in steps
    assert "explore --reproduce infra/verify-linux/regressions/notes" in steps
    assert steps[-8:] == [
        "explore --time-limit 1m",
        "down",
        "up --fixture productivity",
        "doctor",
        "fixture connect",
        "seed",
        "explore --reproduce failed.bin",
        "down",
    ]


def test_bombadil_sees_only_the_selected_window_even_when_the_capsule_is_first() -> None:
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ selectMain }} from {WINDOW!r};
const url = 'file:///repo/desktop/out/renderer/index.html';
const main = {{ targetId: 'one', type: 'page', url }};
const capsule = {{ targetId: 'two', type: 'page', url: url + '#capsule' }};
assert.deepEqual(selectMain([capsule, main]), [main]);
assert.deepEqual(selectMain([capsule]), []);
assert.deepEqual(selectMain([main, {{...main, targetId:'other'}}]), []);
""")
    assert checked.returncode == 0, checked.stderr


def _stub_devtools_js(ws_path: str, main_url: str, capsule_url: str) -> str:
    return f"""
const devtools = createServer((req, res) => {{
  res.setHeader('Content-Type', 'application/json');
  if (req.url === '/json/version') {{
    const url = `ws://${{host}}:${{devtools.address().port}}{ws_path}`;
    res.end(JSON.stringify({{ Browser: 'Chrome/Test', webSocketDebuggerUrl: url }}));
  }} else if (req.url === '/json/list') {{
    res.end(JSON.stringify([
      {{ id: 'capsule-id', type: 'page', url: {capsule_url!r} }},
      {{ id: 'main-id', type: 'page', url: {main_url!r} }},
    ]));
  }} else {{
    res.statusCode = 404;
    res.end();
  }}
}});
const devtoolsWs = new WebSocketServer({{
  server: devtools,
  path: {ws_path!r},
  perMessageDeflate: true,
}});
let upstreamUpgradeHeader = null;
let upstreamExtensions = null;
devtoolsWs.on('connection', (upstream, request) => {{
  upstreamUpgradeHeader = request.headers['sec-websocket-extensions'] ?? '';
  upstreamExtensions = upstream.extensions;
  upstream.on('message', (raw) => {{
    const msg = JSON.parse(raw.toString());
    const result = msg.method === 'Target.getTargets'
      ? {{
          targetInfos: [
            {{ targetId: 'capsule-id', type: 'page', url: {capsule_url!r} }},
            {{ targetId: 'main-id', type: 'page', url: {main_url!r} }},
          ],
        }}
      : {{ echoed: msg.method, params: msg.params }};
    upstream.send(JSON.stringify({{ id: msg.id, result }}));
  }});
}});
"""


def test_explore_proxy_forwards_cdp_without_negotiating_permessage_deflate() -> None:
    main_url = "file:///repo/desktop/out/renderer/index.html"
    capsule_url = f"{main_url}#capsule"
    stub = _stub_devtools_js("/devtools/browser/test", main_url, capsule_url)
    checked = _node(f"""
import assert from 'node:assert/strict';
import {{ once }} from 'node:events';
import {{ createServer }} from 'node:http';
import {{ createRequire }} from 'node:module';
import {{ withMainDebugger }} from {WINDOW!r};

const {{ WebSocket, WebSocketServer }} = createRequire({DESKTOP_PACKAGE!r})('ws');
const host = '127.0.0.1';
{stub}
devtools.listen(0, host);
await once(devtools, 'listening');
try {{
  await withMainDebugger(devtools.address().port, async (proxyUrl, selectedUrl) => {{
    assert.equal(selectedUrl, {main_url!r});
    const version = await (await fetch(`${{proxyUrl}}/json/version`)).json();
    const client = new WebSocket(version.webSocketDebuggerUrl, {{ perMessageDeflate: false }});
    await once(client, 'open');
    try {{
      const sendCdp = async (payload) => {{
        const next = once(client, 'message');
        client.send(JSON.stringify(payload));
        const [reply] = await next;
        return JSON.parse(reply.toString());
      }};
      const targets = await sendCdp({{ id: 1, method: 'Target.getTargets' }});
      assert.deepEqual(targets.result.targetInfos, [
        {{ targetId: 'main-id', type: 'page', url: {main_url!r} }},
      ]);
      const roundTrip = await sendCdp({{
        id: 2,
        method: 'Debugger.resume',
        params: {{ terminateOnResume: false }},
      }});
      assert.deepEqual(roundTrip.result, {{
        echoed: 'Debugger.resume',
        params: {{ terminateOnResume: false }},
      }});
    }} finally {{
      client.close();
      await once(client, 'close');
    }}
  }});
  assert.doesNotMatch(
    upstreamUpgradeHeader,
    /permessage-deflate/i,
    'upstream proxy upgrade must not offer permessage-deflate',
  );
  assert.doesNotMatch(
    upstreamExtensions,
    /permessage-deflate/i,
    'upstream proxy socket must not negotiate permessage-deflate',
  );
}} finally {{
  for (const socket of devtoolsWs.clients) socket.terminate();
  devtoolsWs.close();
  devtools.close();
}}
""")
    assert checked.returncode == 0, checked.stderr


def test_fixture_model_answers_routine_completion_wakes(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location(
        "fixture_model", ROOT / ".claude/skills/verify-atlas/fixture_model.py"
    )
    assert spec and spec.loader
    fixture_model = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture_model)

    with paths.profile_at(tmp_path / "atlas"):
        model = fixture_model.scripted_model()

    body = {
        "model": "gpt-6-luna",
        "stream": False,
        "input": [
            {
                "type": "message",
                "role": "user",
                "content": (
                    "[BackgroundTaskCompletion] Your routine \u201cRenewals\u201d "
                    "(routine_id: r1, task_id: t1) finished."
                ),
            }
        ],
    }
    response = asyncio.run(
        model.handle_async_request(
            httpx2.Request("POST", "https://api.openai.com/v1/responses", json=body)
        )
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    tool_calls = [item for item in payload["output"] if item["type"] == "function_call"]
    assert len(tool_calls) == 1
    assert tool_calls[0]["name"] == "SendToUser"
    args = json.loads(tool_calls[0]["arguments"])
    assert args["end_turn"] is True
    assert args["content"]
