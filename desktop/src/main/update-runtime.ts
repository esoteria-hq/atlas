// Updates and draft persistence over local IPC, with a guarded ordinary quit transaction, and a
// ready update installed while the user is away (update-while-away.ts).
import {
  clientHeaders,
  isDesktopVersion,
  isReleaseChannel,
  type ReleaseChannel,
} from "../shared/client-version";
import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { app, BrowserWindow, powerMonitor } from "electron";
import { answer, tell } from "./answer";
import { updatesEdge } from "../preload/edges/updates";
import type { UpdateState } from "../preload/bridge";
import type { Compatibility } from "../contract/generated";
import { isRecord, readJson } from "../shared/narrow";
import { type ReleaseNotes, readReleaseNotes } from "../shared/release-notes";
import { type Connection, readConnection } from "./connection";
import { readUpdateChannel, writeUpdateChannel } from "./desktop-state";
import { startDrafts } from "./draft-runtime";
import { coordinateQuit } from "./update-quit";
import { nativeUpdateDriver } from "./update-driver";
import { CANT_GET_UPDATE, createUpdater, type UpdateReceipt } from "./updater";
import { AWAY_SECONDS, installWhileAway } from "./update-while-away";
import { setQuitting, showMainWindow } from "./windows";
import { atlasHome } from "./atlas-home";
import { startups } from "./startups";
import { ownAppImage } from "./appimage";
import { mainFetch } from "./network";
import { moveToApplications, needsMoveToApplications } from "./move-to-applications";

const CHECK_EVERY_MS = 15 * 60_000;
const HOME = atlasHome();

export interface UpdateRuntime {
  state(): UpdateState;
  /** The user's own Update (the tray's Restart to update). */
  install(): Promise<string | null>;
  /** Stops active work and installs now when the user chooses Stop and update. */
  stopAndInstall(): Promise<string | null>;
  /** An install Atlas starts itself, never of a version that couldn't start here. */
  installOnItsOwn(): Promise<string | null>;
  /** The could-not-start window's Update, whatever the keys say. */
  installAtFailedStart(): Promise<string | null>;
  onState(listener: () => void): () => void;
  stop(): void;
}

export function startUpdates(
  window: BrowserWindow,
  busy: () => boolean,
  stopWork?: () => Promise<void>,
): UpdateRuntime {
  const listeners = new Set<() => void>();
  const saveDrafts = startDrafts(window);
  let shutdown = false;
  let watchdog: ReturnType<typeof setTimeout> | undefined;
  // On Linux only the AppImage updates itself; Atlas run any other way is updated as it was put there.
  const supported =
    app.isPackaged &&
    (process.platform === "darwin" ||
      process.platform === "win32" ||
      (process.platform === "linux" && ownAppImage(process.env, process.execPath) !== null));
  const stamp = installedStamp();
  let channel: ReleaseChannel = readUpdateChannel();
  const updater = createUpdater({
    current: app.getVersion(),
    build: stamp?.commit ?? null,
    builtAt: stamp?.builtAt ?? null,
    notes: stamp?.notes ?? null,
    channel: {
      current: channel,
      onChange: (next) => {
        channel = writeUpdateChannel(next);
      },
    },
    ...(supported && {
      driver: nativeUpdateDriver(
        process.platform,
        (error) => updater.fail(new Error(CANT_GET_UPDATE, { cause: error })),
        () => channel,
      ),
    }),
    shutdown: () => shutdown,
    busy,
    ...(stopWork && { stopWork }),
    moveRequired: () => needsMoveToApplications(),
    couldNotStart: startups().read().couldNotStart?.version ?? null,
    prepare: saveDrafts,
    receipt: updateReceipt(),
    compatibility: readCompatibility,
    publish: (state) => {
      for (const listener of listeners) listener();
      for (const window of BrowserWindow.getAllWindows())
        tell(window.webContents, updatesEdge.part.onState, state);
      clearTimeout(watchdog);
      if (state.phase === "installing")
        watchdog = setTimeout(() => {
          setQuitting(false);
          updater.fail(
            new Error(
              "Atlas has not restarted. Quit Atlas and open it again to finish, or check for updates again.",
            ),
          );
        }, 15_000);
    },
  });
  answerUpdates(updater);
  const quit = coordinateQuit({
    state: updater.state,
    installable: updater.installable,
    install: updater.installOnItsOwn,
    busy,
    heldBack: updater.heldBack,
    save: saveDrafts,
    quit: () => app.quit(),
    show: showMainWindow,
    fail: updater.fail,
    resetQuitting: () => setQuitting(false),
  });
  const shuttingDown = () => {
    shutdown = true;
    updater.abortWaitForShutdown();
    quit.shutdown();
  };
  powerMonitor.on("shutdown", shuttingDown);
  window.on("query-session-end", shuttingDown);
  window.on("session-end", shuttingDown);
  const beforeQuit = (event: Electron.Event) => {
    void quit.beforeQuit(event);
  };
  app.on("before-quit", beforeQuit);
  void updater.check();
  const timer = setInterval(() => void updater.check(), CHECK_EVERY_MS);
  const stopAway = installWhileAway({
    ready: () =>
      updater.state().phase === "ready" && !updater.state().moveRequired && !updater.heldBack(),
    away: () => ({
      locked: powerMonitor.getSystemIdleState(AWAY_SECONDS) === "locked",
      idleSeconds: powerMonitor.getSystemIdleTime(),
    }),
    install: () => updater.installOnItsOwn(true),
  });
  let checkedAt = Date.now();
  const focus = () => {
    if (Date.now() - checkedAt < 60_000) return;
    checkedAt = Date.now();
    void updater.check();
  };
  app.on("browser-window-focus", focus);
  const stop = () => {
    clearInterval(timer);
    stopAway();
    clearTimeout(watchdog);
    app.off("before-quit", beforeQuit);
    app.off("browser-window-focus", focus);
    powerMonitor.off("shutdown", shuttingDown);
    window.off("query-session-end", shuttingDown);
    window.off("session-end", shuttingDown);
    listeners.clear();
  };
  return {
    state: updater.state,
    install: () => updater.install(),
    stopAndInstall: () => updater.stopAndInstall(),
    installOnItsOwn: () => updater.installOnItsOwn(true),
    installAtFailedStart: updater.installAtFailedStart,
    onState: (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    stop,
  };
}

function answerUpdates(updater: ReturnType<typeof createUpdater>) {
  answer(updatesEdge, {
    state: () => updater.state(),
    check: () => updater.check(),
    install: () => updater.install(),
    stopAndInstall: () => updater.stopAndInstall(),
    moveToApplications: () => moveToApplications(),
    setChannel: (_event, next: unknown) =>
      updater.setChannel(isReleaseChannel(next) ? next : "stable"),
  });
}

/** The oldest desktop version the server takes, or null when it can't say; with the version it
 * runs itself, null when it doesn't say, which the updater never needs. */
export async function readCompatibility(
  server: Connection | null = readConnection(),
): Promise<(Pick<Compatibility, "min_version"> & { version: string | null }) | null> {
  if (!server) return null;
  try {
    const response = await mainFetch(server.serverUrl + "/client/compatibility", {
      headers: clientHeaders(server.token),
      signal: AbortSignal.timeout(5_000),
    });
    if (!response.ok) return null;
    const body: unknown = await response.json();
    if (!isRecord(body)) return null;
    const { min_version, version } = body;
    return typeof min_version === "string" && isDesktopVersion(min_version)
      ? { min_version, version: typeof version === "string" ? version : null }
      : null;
  } catch {
    return null;
  }
}

/** This build's commit, when it was made (null: a release stamped before it was kept) and what is
 * new in it, as scripts/package-desktop.mjs stamped it; null when unpackaged or the stamp isn't
 * this build's. */
export function installedStamp(): InstalledStamp | null {
  if (!app.isPackaged) return null;
  try {
    return readStamp(
      readFileSync(join(process.resourcesPath, "atlas-release.json"), "utf8"),
      app.getVersion(),
    );
  } catch {
    return null;
  }
}

export interface InstalledStamp {
  commit: string;
  builtAt: number | null;
  notes: ReleaseNotes | null;
  /** The id the Windows installer gives Atlas's shortcut, which names its notifications; null in
   * a stamp from before it was kept. */
  appId: string | null;
}

/** The stamp in `text` when it is `version`'s, else null. Notes that aren't the notes script's
 * shape are no notes; the rest of the stamp still holds. */
export function readStamp(text: string, version: string): InstalledStamp | null {
  const stamp = readJson(text);
  if (!isRecord(stamp)) return null;
  const { commit, builtAt, notes, appId } = stamp;
  if (stamp.version !== version || typeof commit !== "string" || !/^[0-9a-f]{40}$/.test(commit))
    return null;
  const built = typeof builtAt === "string" ? Date.parse(builtAt) : NaN;
  return {
    commit,
    builtAt: Number.isNaN(built) ? null : built,
    notes: readReleaseNotes(notes),
    appId: typeof appId === "string" ? appId : null,
  };
}

export function updateReceipt(home = HOME) {
  const path = join(home, "update-receipt.json");
  return {
    read: (): UpdateReceipt | null => {
      let receipt: unknown;
      try {
        receipt = readJson(readFileSync(path, "utf8"));
      } catch {
        return null;
      }
      if (!isRecord(receipt)) return null;
      const { version, commit } = receipt;
      return typeof version === "string" && typeof commit === "string" ? { version, commit } : null;
    },
    write: (receipt: UpdateReceipt | null) => {
      mkdirSync(home, { recursive: true, mode: 0o700 });
      writeFileSync(path + ".tmp", JSON.stringify(receipt), { mode: 0o600 });
      renameSync(path + ".tmp", path);
    },
  };
}
