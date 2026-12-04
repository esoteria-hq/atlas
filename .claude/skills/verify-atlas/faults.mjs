// Fault switches (`fault <name>`): a throwaway run's app or engine misbehaves on purpose, so a
// recipe can show what the user sees when a Stop is refused, an answer comes late, a passkey or a
// sign-in fails, or a card is withdrawn with no reason; and so a recipe can reach a first run's
// screens: a computer never signed in (`never-signed-in`), a just-paid Atlas still being built
// (`setting-up`, then `built`), each by rewriting the run's own sign-in file and reopening the
// app, and a first launch's sign-in that the browser finished (`sign-in-succeeds`). Never on a
// kept profile or a website run.
import { spawn } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import net from "node:net";
import { dirname, join } from "node:path";
import { appUpdateScene, UPDATE_SCENE_NAMES, UPDATE_SCENES, windowNextDay } from "./update-states.mjs";
import { fileURLToPath } from "node:url";

// Past the desktop's 30 s wait for an answer (`REQUEST_TIMEOUT_MS`, shared/engine-client.ts).
const LATE_SECONDS = 40;

// The app's IPC channels a switch makes fail (each in its file under desktop/src/preload/edges/).
const FAILING_CHANNELS = {
  "passkey-fails": "atlas:passkey-create",
  "sign-in-fails": "atlas:sign-in-start",
};

/** Every switch as `fault` takes it: the one list `help` and `fault`'s refusal print. */
export const FAULT_NAMES = [
  "refuse-stop",
  "late <method> [seconds]",
  "stray <method> [seconds]",
  "drop",
  "passkey-fails",
  "sign-in-fails",
  "sign-in-succeeds",
  "never-signed-in",
  "setting-up",
  "built",
  "withdraw <card-id>",
  `update ${UPDATE_SCENE_NAMES.join("|")}`,
  "off",
].join(" | ");

/** Runs in the main window: arms (or, for "off", disarms) a fault on the socket the window opens
 * to the engine. "refuse-stop" sends each chat Stop (`session.interrupt`) naming a chat the
 * engine doesn't know, so the engine refuses it; "late" holds each request of `method` for
 * `seconds`, then sends it; "stray" holds it as long, then sends it on whichever socket is open
 * then, as a request on a socket the window gave up on reaches the engine late; "drop" closes the
 * socket at its next frame, which a connection check sends at once, as a lost network would.
 * Returns the faults armed. Kept on `window`, so a reload disarms it. */
export function windowFault(change, win = globalThis) {
  const sockets = win.WebSocket.prototype;
  const kept = (win.__atlasVerifyFaults ??= { send: sockets.send, armed: {} });
  if (change.name === "off") {
    sockets.send = kept.send;
    kept.armed = {};
    return [];
  }
  kept.armed[change.name] = change;
  const send = kept.send;
  sockets.send = function (data) {
    const faults = win.__atlasVerifyFaults;
    if (faults.armed.drop) {
      delete faults.armed.drop;
      return this.close();
    }
    faults.open = this;
    let frame;
    try {
      frame = JSON.parse(data);
    } catch {
      return send.call(this, data);
    }
    const { armed } = win.__atlasVerifyFaults;
    if (armed["refuse-stop"] && frame.method === "session.interrupt") {
      const params = { ...frame.params, session_id: "verify-fault-unknown-chat" };
      return send.call(this, JSON.stringify({ ...frame, params }));
    }
    if (armed.stray && frame.method === armed.stray.method) {
      win.setTimeout(() => {
        try {
          send.call(win.__atlasVerifyFaults.open, data);
        } catch {
          // No socket opened since: the request is lost.
        }
      }, armed.stray.seconds * 1000);
      return undefined;
    }
    if (armed.late && frame.method === armed.late.method) {
      win.setTimeout(() => {
        try {
          send.call(this, data);
        } catch {
          // The socket closed meanwhile: the request is lost, as one on a dropped line is.
        }
      }, armed.late.seconds * 1000);
      return undefined;
    }
    return send.call(this, data);
  };
  if (change.name === "drop") win.dispatchEvent(new Event("online"));
  return Object.keys(kept.armed);
}

/** Runs in the app's main process: makes the IPC `channel` fail with `words` (or, for "off",
 * gives every channel back its own handler). Returns the channels failing. */
export function appFault(change, ipcMain) {
  const handlers = ipcMain._invokeHandlers;
  if (!(handlers instanceof Map)) throw new Error("this Electron keeps its IPC handlers elsewhere");
  const kept = (globalThis.__atlasVerifyFaults ??= {});
  if (change.name === "off") {
    for (const [channel, handler] of Object.entries(kept)) {
      handlers.set(channel, handler);
      delete kept[channel];
    }
    return [];
  }
  const own = kept[change.channel] ?? handlers.get(change.channel);
  if (!own) throw new Error(`the app has no handler on ${change.channel}`);
  kept[change.channel] = own;
  handlers.set(change.channel, async () => {
    throw new Error(change.words);
  });
  return Object.keys(kept);
}

/** Runs in the app's main process: Continue with Google or Microsoft ends signed in with no browser
 * and no Esoteria server, keeping the key apart from client.json at `change.path` as main does on a
 * first launch where Atlas runs here (main/self-hosting/esoteria-sign-in.ts). `fault off` gives the
 * app its own sign-in back. Returns the channels changed. */
export function appSignInSucceeds(change, ipcMain, require) {
  const { writeFileSync } = require("node:fs");
  const handlers = ipcMain._invokeHandlers;
  if (!(handlers instanceof Map)) throw new Error("this Electron keeps its IPC handlers elsewhere");
  const kept = (globalThis.__atlasVerifyFaults ??= {});
  kept[change.channel] ??= handlers.get(change.channel);
  handlers.set(change.channel, async () => {
    const key = { server_url: "https://atlas.esoteria.ai", token: "verify-sign-in" };
    writeFileSync(change.path, JSON.stringify(key), { mode: 0o600 });
    return "signed-in";
  });
  return Object.keys(kept);
}

/** Runs in the app's main process: writes the run's sign-in file as `change.client` (or removes
 * it, for null: a computer never signed in), then reopens the app, as Sign out does, so it starts
 * from that file. The reopened app keeps its DevTools and inspector ports. */
export function appSignsInAs(change, _ipcMain, require) {
  const { rmSync, writeFileSync } = require("node:fs");
  const { app } = require("electron");
  if (change.client === null) rmSync(change.path, { force: true });
  else writeFileSync(change.path, JSON.stringify(change.client));
  setTimeout(() => {
    app.relaunch();
    app.quit();
  }, 200);
  return "reopening";
}

/** A port nothing listens on. */
function freePort() {
  return new Promise((done, failed) => {
    const probe = net.createServer();
    probe.on("error", failed);
    probe.listen(0, "127.0.0.1", () => {
      const { port } = probe.address();
      probe.close(() => done(port));
    });
  });
}

/** Where `fault built` says the run's Atlas is built (`plan-gate.mjs` reads it). */
const builtFile = (state) => join(dirname(state.home), "atlas-built");

/** Starts the stand-in Plan check between the app and `state`'s engine, in a process group of its
 * own; it stops when the engine does. Returns its port. */
async function startPlanGate(state) {
  const port = await freePort();
  const gate = join(dirname(fileURLToPath(import.meta.url)), "plan-gate.mjs");
  const child = spawn(
    process.execPath,
    [gate, String(port), String(state.enginePort), builtFile(state)],
    { detached: true, stdio: "ignore" },
  );
  child.unref();
  return port;
}

/** Runs `fn(change, ipcMain, require)` in the app's main process through its Node inspector on
 * `port`. */
async function inMainProcess(port, fn, change) {
  const [target] = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((done, failed) => {
    socket.onopen = done;
    socket.onerror = () => failed(new Error("the app's inspector refused the connection"));
  });
  try {
    // The inspector's command line `require` reaches Electron's own modules.
    const expression = `(${fn})(${JSON.stringify(change)}, require("electron").ipcMain, require)`;
    socket.send(
      JSON.stringify({
        id: 1,
        method: "Runtime.evaluate",
        params: { expression, includeCommandLineAPI: true, awaitPromise: true, returnByValue: true },
      }),
    );
    const answer = await new Promise((done) => {
      socket.onmessage = (event) => {
        const message = JSON.parse(String(event.data));
        if (message.id === 1) done(message.result);
      };
    });
    if (answer.exceptionDetails)
      throw new Error(answer.exceptionDetails.exception?.description ?? answer.exceptionDetails.text);
    return answer.result.value;
  } finally {
    socket.close();
  }
}

/** The task whose Stop withdraws `cardId` (`action_reviews`, as `ApprovalDesk.withdraw_task`
 * reads it), from the run's profile, read only; null for a card no task holds. */
async function cardTask(home, cardId) {
  const { DatabaseSync } = await import("node:sqlite");
  const database = new DatabaseSync(`${home}/atlas.db`, { readOnly: true });
  try {
    const row = database
      .prepare("SELECT task_id FROM action_reviews WHERE card_id = ?")
      .get(cardId);
    return row?.task_id ?? null;
  } finally {
    database.close();
  }
}

/** Why `state`'s run takes no fault: a kept profile holds real accounts, and a website run has no
 * desktop app. Null when it takes one. */
export function faultRefusal(state) {
  if (state.kept !== undefined) return "faults are for throwaway runs, never a kept profile";
  if (state.website) return "faults are for the desktop app's runs, not a website run";
  return null;
}

/** `fault <name> [args]`: arms a switch on `state`'s run, or with `off` disarms every one. Returns
 * the line to print. */
export async function fault({ state, args, rpc, withMain, fail }) {
  const refused = faultRefusal(state);
  if (refused) fail(refused);
  const [name, ...rest] = args;
  const inWindow = (change) => withMain(state, (page) => page.evaluate(windowFault, change));
  if (name === "off") {
    await inWindow({ name: "off" });
    if (state.inspectPort) await inMainProcess(state.inspectPort, appFault, { name: "off" });
    return "every fault off";
  }
  if (name === "refuse-stop") {
    const armed = await inWindow({ name });
    return `armed in the window: ${armed.join(", ")}; each Stop names a chat the engine doesn't know (a reload or \`fault off\` ends it)`;
  }
  if (name === "late" || name === "stray") {
    const [method, seconds = String(LATE_SECONDS)] = rest;
    if (!/^[a-z_]+\.[a-z_.]+$/.test(method ?? ""))
      fail(`fault ${name} needs an engine method, e.g. approval.decide`);
    if (!(Number(seconds) > 0)) fail(`fault ${name} takes a number of seconds`);
    const armed = await inWindow({ name, method, seconds: Number(seconds) });
    const how = name === "stray" ? "on the socket open then" : "on its own socket";
    return `armed in the window: ${armed.join(", ")}; each ${method} reaches the engine ${seconds} s late, ${how} (a reload or \`fault off\` ends it)`;
  }
  if (name === "drop") {
    await inWindow({ name });
    return "the window's socket closes at its next frame (a connection check sends one now); the window dials again";
  }
  if (Object.hasOwn(FAILING_CHANNELS, name)) {
    if (!state.inspectPort) fail("this run's app has no inspector: start the run again with up");
    const change = { name, channel: FAILING_CHANNELS[name], words: `verify fault: ${name}` };
    const failing = await inMainProcess(state.inspectPort, appFault, change);
    return `failing in the app: ${failing.join(", ")} (until \`fault off\` or the app restarts)`;
  }
  if (name === "sign-in-succeeds") {
    if (!state.inspectPort) fail("this run's app has no inspector: start the run again with up");
    const change = {
      name,
      channel: "atlas:sign-in-start",
      path: join(state.home, "esoteria-sign-in.json"),
    };
    await inMainProcess(state.inspectPort, appSignInSucceeds, change);
    return "Continue with Google or Microsoft now signs in at once, keeping its key apart in esoteria-sign-in.json (until `fault off` or the app restarts)";
  }
  if (name === "never-signed-in" || name === "setting-up") {
    if (!state.inspectPort) fail("this run's app has no inspector: start the run again with up");
    const path = join(state.home, "client.json");
    let client = null;
    if (name === "setting-up") {
      const port = await startPlanGate(state);
      client = { ...JSON.parse(readFileSync(path, "utf8")), server_url: `http://127.0.0.1:${port}` };
    }
    await inMainProcess(state.inspectPort, appSignsInAs, { path, client });
    return name === "setting-up"
      ? "the app reopens behind a Plan check that says Atlas is being set up, until `fault built` (retry a command refused while it reopens)"
      : "the app reopens as a computer never signed in: Welcome to Atlas (retry a command refused while it reopens; a new `up` signs it in again)";
  }
  if (name === "built") {
    writeFileSync(builtFile(state), "");
    return "the Plan check now says Atlas is built: the app reaches its engine at its next check";
  }
  if (name === "withdraw") {
    const [cardId] = rest;
    if (!cardId) fail("fault withdraw needs a card id (rpc approval.list)");
    const task = await cardTask(state.home, cardId);
    if (!task) fail(`no task holds card ${cardId}, so no Stop withdraws it`);
    await rpc(state.enginePort, "task.stop", { task_id: task });
    return `stopped task ${task} (task.stop): its waiting cards are withdrawn with no reason`;
  }
  if (name === "update") {
    const [scene] = rest;
    if (!state.inspectPort) fail("this run's app has no inspector: start the run again with up");
    if (scene === "next-day")
      return withMain(state, async (page) => {
        const said = await page.evaluate(windowNextDay);
        await page.reload({ waitUntil: "load" });
        return `${said}; the window reloaded`;
      });
    if (scene !== "off" && !Object.hasOwn(UPDATE_SCENES, scene ?? ""))
      fail(`fault update takes ${UPDATE_SCENE_NAMES.join(" | ")}`);
    const shown = await inMainProcess(state.inspectPort, appUpdateScene, {
      state: scene === "off" ? null : UPDATE_SCENES[scene],
    });
    return scene === "off"
      ? `the app's own update state again (${shown})`
      : `the app shows the update as ${scene} (${shown}) until \`fault update off\` or the app restarts`;
  }
  fail(`fault takes ${FAULT_NAMES}`);
}
