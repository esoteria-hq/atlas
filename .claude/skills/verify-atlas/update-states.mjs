// `fault update <scene>`: a run's app shows an update as main's updater would tell it, so a
// recipe can reach the rail's update card. A run's app is unpackaged and has no updater, so the
// state comes in through main's own channel for it (`atlas:update-state`, the updates edge): its
// answer to the window's ask, and its push. Main's own pushes are held back while a scene shows.
// `next-day` moves the card's Later back a day, what midnight looks like to it, and reloads the
// window.

const NOTES = {
  new: [
    { name: "What's new", sentence: "Each new version of Atlas says what changed before it restarts." },
    { name: "Calendar holds", sentence: "Atlas holds time on your calendar for a deal's next step." },
  ],
  fixed: ["A chat no longer turns bold again after Atlas checks back in it."],
  moreFixes: 4,
};

const OFFERED = {
  latest: "0.1.9",
  available: true,
  tooOld: false,
  tooOldBecause: null,
  checks: true,
  canUpdate: true,
  error: null,
};

/** Each scene's update state, less this app's own version, which main adds. */
export const UPDATE_SCENES = {
  downloading: { ...OFFERED, phase: "downloading", progress: 42, latestNotes: NOTES },
  ready: { ...OFFERED, phase: "ready", progress: 100, latestNotes: NOTES },
  "ready-without-notes": { ...OFFERED, phase: "ready", progress: 100, latestNotes: null },
  failed: {
    ...OFFERED,
    phase: "failed",
    progress: 42,
    error: "Atlas couldn't check for an update. It tries again on its own.",
    latestNotes: NOTES,
  },
  arrived: {
    latest: null,
    available: false,
    tooOld: false,
    checks: true,
    canUpdate: true,
    phase: "idle",
    justUpdated: true,
    currentNotes: NOTES,
  },
};

export const UPDATE_SCENE_NAMES = [...Object.keys(UPDATE_SCENES), "next-day", "off"];

/** Runs in the app's main process: answers and pushes `change.state` (this app's version added)
 * on the update channel, holding main's own pushes back; with `change.state` null, gives the
 * channel back to main and pushes its answer again. Returns the phase shown. */
export async function appUpdateScene(change, ipcMain, require) {
  // Sent to main as its source, so it names nothing outside itself.
  const CHANNEL = "atlas:update-state";
  const { app, BrowserWindow } = require("electron");
  const handlers = ipcMain._invokeHandlers;
  if (!(handlers instanceof Map)) throw new Error("this Electron keeps its IPC handlers elsewhere");
  const kept = (globalThis.__atlasVerifyUpdates ??= { own: handlers.get(CHANNEL), sends: new Map() });
  for (const window of BrowserWindow.getAllWindows()) {
    const contents = window.webContents;
    if (kept.sends.has(contents)) continue;
    const send = contents.send.bind(contents);
    kept.sends.set(contents, send);
    contents.send = (channel, ...args) => {
      if (channel === CHANNEL && globalThis.__atlasVerifyUpdates?.scene) return;
      send(channel, ...args);
    };
  }
  if (change.state === null) {
    kept.scene = null;
    handlers.set(CHANNEL, kept.own);
    // Main answers only Atlas's own page in a window's top frame, so the ask comes from one: not
    // the could-not-start window's or the Compose ring's.
    const isAppPage = (url) => url.startsWith("file:") && new URL(url).pathname.endsWith("/renderer/index.html");
    const window = BrowserWindow.getAllWindows().find((each) => isAppPage(each.webContents.mainFrame.url));
    if (!window) throw new Error("the app has no window showing Atlas's page to ask its update state from");
    const own = await kept.own({ sender: window.webContents, senderFrame: window.webContents.mainFrame });
    for (const send of kept.sends.values()) send(CHANNEL, own);
    return own.phase;
  }
  kept.scene = { current: app.getVersion(), ...change.state };
  handlers.set(CHANNEL, async () => kept.scene);
  for (const send of kept.sends.values()) send(CHANNEL, kept.scene);
  return kept.scene.phase;
}

/** Runs in the main window: the card's Later, kept as put off yesterday (the caller reloads). */
export function windowNextDay() {
  const key = "atlas.update.card";
  const kept = JSON.parse(localStorage.getItem(key) ?? "null");
  if (!kept?.later) return "no Later is kept";
  const yesterday = new Date(Date.now() - 86_400_000);
  const two = (n) => String(n).padStart(2, "0");
  kept.later.day = `${yesterday.getFullYear()}-${two(yesterday.getMonth() + 1)}-${two(yesterday.getDate())}`;
  localStorage.setItem(key, JSON.stringify(kept));
  return `Later now kept as ${kept.later.day}`;
}
