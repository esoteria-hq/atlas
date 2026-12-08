import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { KeyGesture, type GestureAction } from "../../src/main/hotkeys";
import { HelperClient } from "../../src/main/helper/client";
import type { FocusEvent, KeyEvent } from "../../src/main/helper/protocol";
import { FakeHelperChild } from "./fake-helper";

function startClient() {
  const children: FakeHelperChild[] = [];
  const keys: KeyEvent[] = [];
  const client = new HelperClient({
    spawn: () => {
      const child = new FakeHelperChild();
      children.push(child);
      return child;
    },
    onKeyEvent: (event) => keys.push(event),
  });
  client.start();
  const current = (): FakeHelperChild => {
    const child = children.at(-1);
    if (!child) throw new Error("no helper was spawned");
    return child;
  };
  return { client, children, keys, current };
}

describe("the helper client", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("answers requests in the order they were sent", async () => {
    const { client, current } = startClient();

    const front = client.request({ cmd: "frontmost" });
    const secure = client.request({ cmd: "secure-input" });
    current().reply({ ok: true, app: "Mail", pid: 7 });
    current().reply({ ok: true, enabled: false });

    expect(current().requests).toEqual([{ cmd: "frontmost" }, { cmd: "secure-input" }]);
    await expect(front).resolves.toEqual({ ok: true, app: "Mail", pid: 7 });
    await expect(secure).resolves.toEqual({ ok: true, enabled: false });
  });

  it("passes key events through, even between replies and split across reads", async () => {
    const { client, current, keys } = startClient();

    const armed = client.request({ cmd: "keys" });
    current().print('{"event": "dictate.do');
    current().print('wn"}\n{"ok": true}\n{"event": "dictate.up", "clean": true}\n');

    await expect(armed).resolves.toEqual({ ok: true });
    expect(keys).toEqual([{ event: "dictate.down" }, { event: "dictate.up", clean: true }]);
  });

  it("gives the exact text of a reply whose characters are split across reads", async () => {
    const { client, current } = startClient();
    const text = "Café — 北京 😀";

    const read = client.request({ cmd: "focused-text" });
    for (const byte of Buffer.from(JSON.stringify({ ok: true, text }) + "\n"))
      current().stdout.emit("data", Buffer.from([byte]));

    await expect(read).resolves.toEqual({ ok: true, text });
  });

  it("keeps each key's own time on the helper's clock, and drops one that isn't a number", () => {
    const { current, keys } = startClient();
    current().print(
      '{"event": "compose.down", "at_ns": 86400123456789}\n' +
        '{"event": "compose.up", "clean": true, "at_ns": 86400223456789}\n' +
        '{"event": "dictate.down", "at_ns": "soon"}\n',
    );
    expect(keys).toEqual([
      { event: "compose.down", atNs: 86400123456789 },
      { event: "compose.up", clean: true, atNs: 86400223456789 },
      { event: "dictate.down" },
    ]);
  });

  it("a helper that dies fails what it owed, comes back and re-arms the keys", async () => {
    const { client, children, current } = startClient();
    const keys = {
      cmd: "keys",
      compose: { keycode: 40, modifiers: ["option", "command"] },
      dictate: { keycode: 2, modifiers: ["option", "shift"] },
    };
    const armed = client.request(keys);
    current().reply({ ok: true });
    await armed;

    const owed = client.request({ cmd: "frontmost" });
    current().exit(1);
    await expect(owed).resolves.toEqual({ ok: false, error: "helper_exited" });

    vi.advanceTimersByTime(1_000);
    expect(children).toHaveLength(2);
    expect(current().requests).toEqual([keys]);
  });

  it("restart ends the running helper and starts a new one at once, its keys armed again", async () => {
    const { client, children, current } = startClient();
    const keys = { cmd: "keys", compose: { keycode: 40, modifiers: ["option", "command"] } };
    const armed = client.request(keys);
    current().reply({ ok: true });
    await armed;
    const old = current();

    client.restart();
    vi.advanceTimersByTime(0);

    expect(old.ended).toBe(true);
    expect(children).toHaveLength(2);
    expect(current().requests).toEqual([keys]);
    old.exit(0);
    expect(children).toHaveLength(2);
  });

  it("a helper missing from this computer says so, to what it owed and to what comes after", async () => {
    const { client, current } = startClient();

    const owed = client.request({ cmd: "keys" });
    current().fail("ENOENT");
    await expect(owed).resolves.toEqual({ ok: false, error: "helper_missing" });
    await expect(client.request({ cmd: "keys" })).resolves.toEqual({
      ok: false,
      error: "helper_missing",
    });

    vi.advanceTimersByTime(1_000);
    current().reply({ ok: true });
    expect(client.keysArmed).toBe(true);
    const armed = client.request({ cmd: "keys" });
    current().reply({ ok: true });
    await expect(armed).resolves.toEqual({ ok: true });
    current().exit(1);
    await expect(client.request({ cmd: "keys" })).resolves.toEqual({
      ok: false,
      error: "helper_exited",
    });
  });

  it("a helper that stops answering is killed so later replies can't land on the wrong request", async () => {
    const { client, current } = startClient();
    const hung = current();
    const clock = client.request({ cmd: "clock" });
    hung.reply({ ok: true, now_ns: 1 });
    await clock;

    const insert = client.request({ cmd: "insert-text", text: "Hi" });
    vi.advanceTimersByTime(5_000);

    await expect(insert).resolves.toEqual({ ok: false, error: "helper_timeout" });
    expect(hung.killed).toBe(true);
  });

  it("waits past 26 s for a helper's first start on a PC that has never run it, which took 3.8-26 s", async () => {
    const { client, current } = startClient();
    const starting = current();
    const clock = client.request({ cmd: "clock" });
    const apps = client.request({ cmd: "app-list" });

    vi.advanceTimersByTime(27_000);
    expect(starting.killed).toBe(false);
    starting.reply({ ok: true, now_ns: 1 });
    starting.reply({ ok: true, apps: [] });

    await expect(clock).resolves.toEqual({ ok: true, now_ns: 1 });
    await expect(apps).resolves.toEqual({ ok: true, apps: [] });
  });

  it("gives up on a helper that says nothing for a minute after it starts", async () => {
    const { client, current } = startClient();
    const starting = current();
    const clock = client.request({ cmd: "clock" });

    vi.advanceTimersByTime(60_000);

    await expect(clock).resolves.toEqual({ ok: false, error: "helper_timeout" });
    expect(starting.killed).toBe(true);
  });

  it("gives a helper that comes back after dying the same minute for its own first start", async () => {
    const { client, children, current } = startClient();
    const clock = client.request({ cmd: "clock" });
    current().reply({ ok: true, now_ns: 1 });
    await clock;
    current().exit(1);
    vi.advanceTimersByTime(1_000);
    expect(children).toHaveLength(2);
    const starting = current();

    const apps = client.request({ cmd: "app-list" });
    vi.advanceTimersByTime(20_000);
    expect(starting.killed).toBe(false);
    starting.reply({ ok: true, apps: [] });

    await expect(apps).resolves.toEqual({ ok: true, apps: [] });
  });

  it("waits out the helper's 10 s for an app it opens, which an ARM PC's first launch can take 6 s of", async () => {
    const { client, current } = startClient();
    const clock = client.request({ cmd: "clock" });
    current().reply({ ok: true, now_ns: 1 });
    await clock;
    const opening = client.request({ cmd: "app-resolve", name: "Notepad", launch: true });

    vi.advanceTimersByTime(11_000);
    expect(current().killed).toBe(false);
    current().reply({ ok: true, launched: true });
    await expect(opening).resolves.toMatchObject({ ok: true, launched: true });
  });

  it("waits as long as the rep might take over a permission prompt the request showed", async () => {
    const { client, current } = startClient();
    const asking = client.request({ cmd: "permissions", request: "input_monitoring" });

    vi.advanceTimersByTime(60_000);
    expect(current().killed).toBe(false);
    current().reply({ ok: true, accessibility: true, input_monitoring: true });
    await expect(asking).resolves.toMatchObject({ ok: true, input_monitoring: true });
  });

  it("waits as long for macOS's Contacts prompt, which switching Contacts on shows", async () => {
    const { client, current } = startClient();
    const asking = client.request({ cmd: "contacts-access", request: true });

    vi.advanceTimersByTime(60_000);
    expect(current().killed).toBe(false);
    current().reply({ ok: true, access: "granted" });
    await expect(asking).resolves.toMatchObject({ ok: true, access: "granted" });
  });

  it("skips a line that isn't JSON", async () => {
    const { client, current } = startClient();

    const front = client.request({ cmd: "frontmost" });
    current().print("objc[123]: some framework noise\n");
    current().reply({ ok: true, app: "Notes" });

    await expect(front).resolves.toEqual({ ok: true, app: "Notes" });
  });

  it("fails the request a reply in another shape answers, and the next reply still lines up", async () => {
    const { client, current, keys } = startClient();

    const front = client.request({ cmd: "frontmost" });
    const secure = client.request({ cmd: "secure-input" });
    current().reply({ ok: "yes", app: "Mail" });
    current().reply({ event: "dictate.up" });
    current().reply({ ok: true, enabled: true });

    await expect(front).resolves.toEqual({ ok: false, error: "helper_bad_reply" });
    await expect(secure).resolves.toEqual({ ok: true, enabled: true });
    expect(keys).toEqual([]);
  });
});

it("helper retirement cancels an outstanding press before a missing release can start recording", () => {
  vi.useFakeTimers();
  try {
    const child = new FakeHelperChild(),
      actions: GestureAction[] = [];
    const gesture = new KeyGesture("compose", (action) => actions.push(action));
    const client = new HelperClient({
      spawn: () => child,
      onKeyEvent: (event) => gesture.handle(event),
      onInterrupted: () => gesture.interrupt(),
    });
    client.start();
    child.reply({ event: "compose.down" });
    child.exit(1);
    vi.advanceTimersByTime(200);
    expect(actions).toEqual([{ kind: "prepare" }, { kind: "abandon" }]);
    client.stop();
  } finally {
    vi.useRealTimers();
  }
});

it("a helper that isn't on this computer leaves the backup key's press going each time it's tried again", () => {
  vi.useFakeTimers();
  try {
    const children: FakeHelperChild[] = [];
    const actions: GestureAction[] = [];
    const gesture = new KeyGesture("dictate", (action) => actions.push(action));
    const client = new HelperClient({
      spawn: () => {
        const child = new FakeHelperChild();
        children.push(child);
        return child;
      },
      onKeyEvent: (event) => gesture.handle(event),
      onInterrupted: () => gesture.interrupt(),
    });
    client.start();
    children.at(-1)?.fail("ENOENT");
    gesture.handle({ event: "dictate.down" });
    gesture.handle({ event: "dictate.up", clean: true });

    for (let tries = 0; tries < 6; tries++) {
      vi.advanceTimersByTime(30_000);
      children.at(-1)?.fail("ENOENT");
    }

    expect(children.length).toBeGreaterThan(1);
    expect(actions).toEqual([{ kind: "prepare" }, { kind: "begin", latched: true }]);
    client.stop();
  } finally {
    vi.useRealTimers();
  }
});

it("a restarted helper is suspended before rearming while the picker remains open", async () => {
  vi.useFakeTimers();
  try {
    const { client, current } = startClient();
    const armed = client.request({ cmd: "keys" });
    current().reply({ ok: true });
    await armed;
    const paused = client.request({ cmd: "keys-suspend", on: true });
    current().reply({ ok: true });
    await paused;
    current().exit(1);
    vi.advanceTimersByTime(1_000);
    expect(current().requests).toEqual([{ cmd: "keys-suspend", on: true }, { cmd: "keys" }]);
    current().reply({ ok: true });
    current().reply({ ok: true });
    client.stop();
  } finally {
    vi.useRealTimers();
  }
});

it("remembers rollback keys requested while the helper is down", async () => {
  vi.useFakeTimers();
  try {
    const { client, current } = startClient();
    const trial = { cmd: "keys", compose: { kind: "modifiers", modifiers: ["option", "shift"] } };
    const old = { cmd: "keys", compose: { keycode: 49, modifiers: ["option"] } };
    const armed = client.request(trial);
    current().reply({ ok: true });
    await armed;
    current().exit(1);
    await expect(client.request(old)).resolves.toEqual({ ok: false, error: "helper_exited" });
    vi.advanceTimersByTime(1_000);
    expect(current().requests).toEqual([old]);
    current().reply({ ok: true });
    client.stop();
  } finally {
    vi.useRealTimers();
  }
});

describe("the helper's focus events", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  function focusClient() {
    const children: FakeHelperChild[] = [];
    const focus: FocusEvent[] = [];
    const client = new HelperClient({
      spawn: () => {
        const child = new FakeHelperChild();
        children.push(child);
        return child;
      },
      onKeyEvent: () => undefined,
      onFocusEvent: (event) => focus.push(event),
    });
    client.start();
    const current = (): FakeHelperChild => {
      const child = children.at(-1);
      if (!child) throw new Error("no helper was spawned");
      return child;
    };
    return { client, children, focus, current };
  }

  it("passes each focus event on, and none it doesn't know", () => {
    const { current, focus } = focusClient();

    current().print(
      [
        '{"event": "focus.app", "app": "Dia", "pid": 41, "bundle_id": "company.thebrowser.dia"}',
        '{"event": "focus.window", "pid": 41, "title": "Inbox"}',
        '{"event": "focus.title", "pid": 41}',
        '{"event": "focus.app", "app": "Dia"}',
        '{"event": "focus.elsewhere", "pid": 41}',
        "",
      ].join("\n"),
    );

    expect(focus).toEqual([
      { event: "focus.app", app: "Dia", pid: 41, bundle_id: "company.thebrowser.dia" },
      { event: "focus.window", pid: 41, title: "Inbox" },
      { event: "focus.title", pid: 41 },
    ]);
  });

  it("turns watching the focus on again in a helper that came back, and not once it was turned off", async () => {
    const { client, children, current } = focusClient();
    const on = client.request({ cmd: "watch-focus", on: true });
    current().reply({ ok: true });
    await on;

    current().exit(1);
    vi.advanceTimersByTime(1_000);
    expect(children).toHaveLength(2);
    expect(current().requests).toEqual([{ cmd: "watch-focus", on: true }]);

    current().reply({ ok: true });
    const off = client.request({ cmd: "watch-focus", on: false });
    current().reply({ ok: true });
    await off;
    current().exit(1);
    vi.advanceTimersByTime(2_000);
    expect(children).toHaveLength(3);
    expect(current().requests).toEqual([]);
  });

  it("never spawns or retries when marked unavailable on a platform without a helper", async () => {
    const spawn = vi.fn(() => new FakeHelperChild());
    const client = new HelperClient({
      spawn,
      onKeyEvent: () => undefined,
      unavailable: true,
    });
    client.start();
    vi.advanceTimersByTime(60_000);
    expect(spawn).not.toHaveBeenCalled();
    await expect(client.request({ cmd: "frontmost" })).resolves.toEqual({
      ok: false,
      error: "helper_missing",
    });
  });
});
