// This computer on the device line, started once at launch: the line itself, the traffic line, the
// apps Atlas reaches here, the zone its clock is in, and telling the engine whenever the user uses
// this computer, at most once a minute.
import { execFile } from "node:child_process";
import { realpathSync } from "node:fs";
import { homedir, tmpdir, userInfo } from "node:os";
import { join } from "node:path";
import { app, net, powerMonitor, shell } from "electron";
import type {
  DeviceAsk,
  DeviceRefusalCode,
  FilesOpenParams,
  ScreenAbortReason,
} from "../../contract/generated";
import { isMacConnector } from "../../preload/bridge";
import { atlasHome } from "../atlas-home";
import { answer } from "../answer";
import { canvasRenderHandler } from "../canvas-render";
import { pictureRenderHandler } from "../picture-render";
import { macEdge } from "../../preload/edges/mac";
import { readConnection } from "../connection";
import type { SealedPages } from "../sealed-pages";
import type { AppsHelper } from "../mac-apps/apps";
import { startMacRoute } from "../mac-route";
import { foldersOpen } from "../full-disk-access";
import { folderAccess, folderOpensNow } from "../mac-files/folders";
import { offLimitsOn } from "../mac-files/off-limits";
import { projectFolders } from "../project-folders/find";
import { answerer, CONNECTOR_OF, type DeviceHandlers, DeviceRefused } from "./asks";
import type { ScreenControlController } from "../screen-control";
import { anywherePorts, localApps } from "./local-apps";
import { localConnectors } from "./local-connectors";
import { openDeviceLine } from "./line";
import { openDeflatedLineSocket } from "../ws-socket";
import { watchOnline } from "./online";
import { boxShellOf, macShell, shellOf, stopTree } from "../mac-commands/shell";
import { localCodeTools } from "../code-tools";
import { macJobBox } from "../coding-jobs/box";
import { linuxJobBox } from "../coding-jobs/linux-box";
import { CODING_JOBS_FOLDER, localCodingJobs } from "../coding-jobs/jobs";
import { codingSkillsFolder } from "../coding-jobs/skills";
import { savedFiles } from "../coding-jobs/saved-files";
import { installedOpenCode, thisMachine } from "../coding-jobs/opencode-install";
import { installedPi } from "../coding-jobs/pi-install";
import { collected } from "../coding-jobs/push";
import {
  computerName,
  helloOf,
  platformSaid,
  readThisDevice,
  writeThisDevice,
} from "./this-device";
import { readTimeZone, watchTimeZone } from "./time-zone";

const ACTIVE_EVERY_MS = 60_000;
/** How often finished coding jobs' side copies are looked at again once Atlas started: a Work
 * branch merged while the app runs for days is freed for the user to delete within the hour. */
const CLEAR_AWAY_EVERY_MS = 60 * 60_000;
/** The refusals that mean the computer withholds a permission, which the app's tile then asks for. */
const WITHHELD = new Set<DeviceRefusalCode>([
  "no_permission",
  "accessibility_denied",
  "screen_recording_denied",
]);

export interface StartedDeviceLine {
  active(): void;
  check(): void;
  stop(): void;
  stopWork(): void;
  busy(): boolean;
  screenAborted(leaseId: string, reason: ScreenAbortReason): void;
}

/** The line when it couldn't start (a device.json it can't read): Atlas runs on without it. */
export const NO_DEVICE_LINE: StartedDeviceLine = {
  active: () => undefined,
  check: () => undefined,
  stop: () => undefined,
  stopWork: () => undefined,
  busy: () => false,
  screenAborted: () => undefined,
};

/** `helper`: the Helper, which Apps drives this computer's apps through; `glancesSwitched`: told
 * each time the user flips this Mac's Glances switch; `screenControl`: foreground screen-control
 * controller once started. */
export async function startDeviceLine({
  helper,
  glancesSwitched,
  screenControl,
  sealedPages,
}: {
  helper: AppsHelper;
  glancesSwitched: (on: boolean) => void;
  screenControl?: () => ScreenControlController | undefined;
  sealedPages?: SealedPages;
}): Promise<StartedDeviceLine> {
  let device = readThisDevice();
  const name = await computerName();
  const platform = platformSaid();
  const home = homedir();
  // The account's own home, from macOS rather than HOME: a run started with a stand-in HOME
  // (a verify run's `--files`) still guards it.
  const accountHome = userInfo().homedir;
  const anywhere =
    process.platform === "darwin"
      ? anywherePorts(() => device, home, accountHome, [app.getPath("userData")], {
          open: openOnScreen,
          trash: (real) => shell.trashItem(real),
        })
      : undefined;
  const commands =
    process.platform === "darwin"
      ? {
          user: userInfo().username,
          accountHome,
          atlasFolders: () => [app.getPath("userData"), atlasHome()],
          // Where it really is: the box's profile names /private/var/…, not the /var link.
          scratchRoot: join(realpathSync(tmpdir()), "atlas-commands"),
        }
      : undefined;
  const commandsShell = macShell({
    home,
    env: process.env,
    shell: shellOf(process.platform),
    stop: stopTree(process.platform),
  });
  const offLimitsToJobs = offLimitsOn(
    home,
    [app.getPath("userData"), atlasHome(), join(home, CODING_JOBS_FOLDER)],
    accountHome,
  );
  // Coding jobs, on a Mac and on Linux: each one long-running job in an Atlas folder of its own
  // (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md), a Project folder's in a
  // side copy of it.
  const userData = realOrAsIs(app.getPath("userData"));
  const openCodeFolder = join(userData, "coding-agent");
  const piFolder = join(userData, "pi");
  // What a job's box hides and binds back on either system, where each really is.
  const jobBoxPlaces = {
    home,
    accountHome,
    atlasFolders: [userData, realOrAsIs(atlasHome())],
    programs: [realOrAsIs(openCodeFolder), realOrAsIs(piFolder)],
  };
  const sharedJobBox =
    process.platform === "linux"
      ? linuxJobBox({
          ...jobBoxPlaces,
          // Linux's box binds back no folder that is or holds every job's folder.
          atlasFolders: [...jobBoxPlaces.atlasFolders, realOrAsIs(join(home, CODING_JOBS_FOLDER))],
          filter: join(app.getPath("userData"), "coding-job-filter"),
          arch: process.arch,
        })
      : process.platform === "darwin"
        ? macJobBox({ ...jobBoxPlaces, temp: realpathSync(tmpdir()) })
        : undefined;
  const codeTools = localCodeTools({
    home,
    env: process.env,
    shell: shellOf(process.platform),
    boxShell: boxShellOf(process.platform),
    ...(sharedJobBox !== undefined && { box: sharedJobBox }),
    offLimits: offLimitsToJobs,
    stop: stopTree(process.platform),
  });
  const codingJobs =
    process.platform === "darwin" || process.platform === "linux"
      ? localCodingJobs({
          home,
          shell: shellOf(process.platform),
          boxShell: boxShellOf(process.platform),
          env: process.env,
          openCode: () =>
            installedOpenCode({
              folder: openCodeFolder,
              machine: thisMachine(),
              fetch: (url) => net.fetch(url),
              untar,
            }),
          pi: () =>
            installedPi({
              folder: piFolder,
              install: (into) => installPiPackages(shellOf(process.platform), into),
            }),
          ...(sharedJobBox !== undefined && { box: sharedJobBox }),
          paths: {
            skills: codingSkillsFolder({
              packaged: app.isPackaged,
              resources: process.resourcesPath,
              app: app.getAppPath(),
            }),
            pushes: join(app.getPath("userData"), "coding-job-pushes"),
          },
          host: {
            stop: stopTree(process.platform),
            engine: () => readConnection()?.serverUrl ?? null,
            openFolder: async (folder) => (await shell.openPath(folder)) === "",
          },
          offLimits: offLimitsToJobs,
          ended: (job) => line.codingJobEnded(job),
        })
      : undefined;
  const clearAway = () => void codingJobs?.clearAway();
  clearAway();
  const clearing = codingJobs ? setInterval(clearAway, CLEAR_AWAY_EVERY_MS) : undefined;
  const projects =
    process.platform === "darwin" || process.platform === "linux"
      ? projectFolders({
          home,
          platform: process.platform,
          offLimits: offLimitsToJobs,
          // Linux keeps none of the home folder's folders from Atlas, as macOS does.
          access: (folder) =>
            process.platform === "darwin"
              ? folderAccess({ home, folder, mayOpen: foldersOpen })
              : Promise.resolve("allowed"),
          now: () => Date.now(),
        })
      : undefined;
  const jobsSaved =
    process.platform === "darwin" || process.platform === "linux"
      ? savedFiles(home, openOnScreen)
      : undefined;
  const requireScreen = (): ScreenControlController => {
    const controller = screenControl?.();
    if (!controller)
      throw new DeviceRefused("failed", "Full-screen control isn't ready on this computer.");
    return controller;
  };
  const screenControlHandlers: Partial<DeviceHandlers> = {
    "screen.lease_start": async (params) => requireScreen().leases.start(params),
    "screen.lease_suspend": async (params) => requireScreen().leases.suspend(params),
    "screen.lease_resume": async (params) => requireScreen().leases.resume(params),
    "screen.lease_end": async (params) => {
      const controller = screenControl?.();
      return controller
        ? controller.leases.end(params)
        : { lease_id: params.lease_id, ended: true };
    },
    "screen.screenshot": async (params) =>
      requireScreen().actionHandlers(helper)["screen.screenshot"](params),
    "screen.click": async (params) =>
      requireScreen().actionHandlers(helper)["screen.click"](params),
    "screen.drag": async (params) => requireScreen().actionHandlers(helper)["screen.drag"](params),
    "screen.move": async (params) => requireScreen().actionHandlers(helper)["screen.move"](params),
    "screen.scroll": async (params) =>
      requireScreen().actionHandlers(helper)["screen.scroll"](params),
    "screen.key": async (params) => requireScreen().actionHandlers(helper)["screen.key"](params),
    "screen.type": async (params) => requireScreen().actionHandlers(helper)["screen.type"](params),
    "screen.hit_test": async (params) =>
      requireScreen().actionHandlers(helper)["screen.hit_test"](params),
  };
  const handlers = localApps(
    () => device,
    home,
    anywhere,
    commands,
    helper,
    {
      ...commandsShell.handlers,
      ...codingJobs?.handlers,
      ...projects,
      ...(jobsSaved && { "coding.artifact": jobsSaved.chunk }),
      ...(sealedPages && canvasRenderHandler(sealedPages)),
      ...(sealedPages && pictureRenderHandler(sealedPages)),
      ...screenControlHandlers,
    },
    process.platform !== "darwin"
      ? {
          home,
          accountHome,
          atlasFolders: () => [app.getPath("userData"), atlasHome()],
          open: openOnScreen,
        }
      : undefined,
    codeTools.handlers,
  );
  const answerAsk = answerer(() => device.connectors, handlers);
  const connectors = localConnectors(
    {
      read: () => device,
      write: (next) => {
        const hadScreen = device.connectors.includes("mac_screen_control");
        writeThisDevice(next);
        device = next;
        if (hadScreen && !next.connectors.includes("mac_screen_control")) {
          screenControl?.()?.onSwitchedOff();
        }
      },
      switched: () => line.switched(),
    },
    home,
    anywhere,
    helper,
    jobsSaved,
  );
  const route = startMacRoute({
    read: () => device.macRoute,
    write: (on) => {
      device = { ...device, macRoute: on };
      writeThisDevice(device);
      line.routed(on);
    },
  });
  serveGlancesSwitch({
    read: () => device.connectors.includes("mac_glances"),
    write: (on) => {
      const others = device.connectors.filter((name) => name !== "mac_glances");
      device = { ...device, connectors: on ? [...others, "mac_glances"] : others };
      writeThisDevice(device);
      line.switched();
      glancesSwitched(on);
    },
  });
  let pendingAsks = 0;
  const zone = await watchTimeZone({
    read: () => readTimeZone(),
    moved: (timezone) => line.zoned(timezone),
  });
  const line = openDeviceLine({
    connection: readConnection,
    open: openDeflatedLineSocket,
    hello: () =>
      helloOf(device, { name, platform, timezone: zone.current() }, (folder) =>
        folderOpensNow({ home, folder, mayOpen: foldersOpen }),
      ),
    ready: () => codingJobs?.tellAgain(),
    codingJobHeard: (jobId) => codingJobs?.heard(jobId),
    disconnected: () => screenControl?.()?.onDisconnect(),
    answer: async (ask: DeviceAsk, signal?: AbortSignal) => {
      pendingAsks += 1;
      try {
        return await answerAsk(ask, signal);
      } catch (error) {
        if (error instanceof DeviceRefused && WITHHELD.has(error.code)) {
          const connector = CONNECTOR_OF[ask.method];
          if (connector && isMacConnector(connector)) connectors.refusedBy(connector);
        }
        throw error;
      } finally {
        pendingAsks -= 1;
      }
    },
  });
  let toldAt = 0;
  const active = () => {
    if (Date.now() - toldAt < ACTIVE_EVERY_MS) return;
    toldAt = Date.now();
    line.active();
  };
  app.on("browser-window-focus", active);
  powerMonitor.on("suspend", () => {
    line.sleep();
    route?.sleep();
  });
  powerMonitor.on("unlock-screen", () => {
    active();
    line.check();
  });
  powerMonitor.on("resume", () => {
    active();
    line.check();
    route?.wake();
    zone
      .check()
      .catch((error: unknown) =>
        console.warn(`[device] couldn't read the time zone: ${String(error)}`),
      );
  });
  const online = watchOnline({ isOnline: () => net.isOnline(), cameBack: () => line.check() });
  return {
    active,
    check: () => line.check(),
    stop: () => {
      online.stop();
      zone.stop();
      line.stop();
      route?.stop();
      commandsShell.stopAll();
      codeTools.stopAll();
      clearInterval(clearing);
      codingJobs?.stopAll();
    },
    stopWork: () => {
      commandsShell.stopAll();
      codeTools.stopAll();
      codingJobs?.stopAll();
    },
    busy: () =>
      pendingAsks > 0 || commandsShell.busy() || codeTools.busy() || (codingJobs?.busy() ?? false),
    screenAborted: (leaseId, reason) => line.screenAborted(leaseId, reason),
  };
}

/** The Glances switch the window reads and flips (`window.atlas.mac.glances`): null on a computer
 * that is neither a Mac nor a PC, which has none. */
function serveGlancesSwitch(stored: { read(): boolean; write(on: boolean): void }): void {
  const glances = process.platform === "darwin" || process.platform === "win32";
  answer(macEdge, {
    glances: () => (glances ? stored.read() : null),
    switchGlances: (_event, on: unknown) => {
      if (!glances) return null;
      if (stored.read() !== (on === true)) stored.write(on === true);
      return stored.read();
    },
  });
}

async function openOnScreen(real: string, how: FilesOpenParams["how"]): Promise<void> {
  if (how === "finder") {
    shell.showItemInFolder(real);
    return;
  }
  const problem = await shell.openPath(real);
  if (problem) throw new DeviceRefused("failed", `Atlas couldn't open it: ${problem}`);
}

function realOrAsIs(path: string): string {
  try {
    return realpathSync(path);
  } catch {
    return path;
  }
}

function untar(archive: string, into: string): Promise<void> {
  return new Promise((resolve, reject) => {
    execFile("tar", ["-xzf", archive, "-C", into], { windowsHide: true }, (error) =>
      error ? reject(error) : resolve(),
    );
  });
}

async function installPiPackages(
  shell: (command: string) => { program: string; args: string[] },
  into: string,
): Promise<void> {
  const ran = await collected(
    shell("npm ci --omit=dev --no-audit --no-fund --loglevel=error"),
    into,
    process.env,
  );
  if (ran.code !== 0) {
    const detail = ran.output.trim();
    throw new Error(
      detail
        ? `npm ci failed (${ran.code ?? "signal"}): ${detail}`
        : `npm ci failed (${ran.code ?? "signal"}).`,
    );
  }
}
