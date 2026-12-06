// This computer on the device line, started once at launch: the line itself (open while Atlas runs,
// window or not), the traffic line while the cloud computer's browsing goes through this Mac, the
// apps Atlas reaches here (Notes, Messages, Files, Commands, Apps, Obsidian) with the switches the window
// shows for them and for Files' folders, the zone its clock is in (read at launch, every five
// minutes and on wake; the engine hears each move), and telling the engine whenever the rep uses
// this computer: a window focused, the screen unlocked, the Mac woken, a Dictate or Compose key
// (through `active`), at most once a minute. Waking, unlocking or coming back online checks the line.
// It keeps this Mac's Glances switch too, which the window flips in Settings and the Glance watcher
// is told of (`../glances`).
import { execFile } from "node:child_process";
import { realpathSync } from "node:fs";
import { homedir, tmpdir, userInfo } from "node:os";
import { join } from "node:path";
import { app, net, powerMonitor, shell } from "electron";
import type { DeviceAsk, DeviceRefusalCode, FilesOpenParams } from "../../contract/generated";
import { isMacConnector } from "../../preload/bridge";
import { atlasHome } from "../atlas-home";
import { answer } from "../answer";
import { macEdge } from "../../preload/edges/mac";
import { readConnection } from "../connection";
import type { AppsHelper } from "../mac-apps/apps";
import { startMacRoute } from "../mac-route";
import { foldersOpen } from "../full-disk-access";
import { folderAccess, folderOpensNow } from "../mac-files/folders";
import { offLimitsOn } from "../mac-files/off-limits";
import { projectFolders } from "../project-folders/find";
import { answerer, CONNECTOR_OF, DeviceRefused } from "./asks";
import { anywherePorts, localApps } from "./local-apps";
import { localConnectors } from "./local-connectors";
import { type LineSocket, openDeviceLine, type SocketEvents } from "./line";
import { watchOnline } from "./online";
import { boxShellOf, macShell, shellOf, stopTree } from "../mac-commands/shell";
import { hasSandboxExec } from "../mac-commands/run";
import { jobBoxProfile } from "../coding-jobs/box";
import { linuxJobBox } from "../coding-jobs/linux-box";
import { CODING_JOBS_FOLDER, macCodingJobs } from "../coding-jobs/jobs";
import { codingSkillsFolder } from "../coding-jobs/skills";
import { savedFiles } from "../coding-jobs/saved-files";
import { installedOpenCode, thisMachine } from "../coding-jobs/opencode-install";
import {
  computerName,
  helloOf,
  platformSaid,
  readThisDevice,
  writeThisDevice,
} from "./this-device";
import { readTimeZone, watchTimeZone } from "./time-zone";

/** The rep using this computer is told the engine this often at most. */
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

/** `helper`: the Helper, which Apps drives this computer's apps through; `glancesSwitched`: told
 * each time the user flips this Mac's Glances switch. */
export async function startDeviceLine({
  helper,
  glancesSwitched,
}: {
  helper: AppsHelper;
  glancesSwitched: (on: boolean) => void;
}): Promise<{
  active(): void;
  stop(): void;
  busy(): boolean;
}> {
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
  // Commands that change the computer, as the user; their jobs outlast the ask that started them.
  const commandsShell = macShell({
    home,
    env: process.env,
    shell: shellOf(process.platform),
    stop: stopTree(process.platform),
  });
  // Atlas's own folders, its coding jobs' among them, are no project of the user's: a coding job
  // never works in them, and the walk for Project folders never lists them.
  const offLimitsToJobs = offLimitsOn(
    home,
    [app.getPath("userData"), atlasHome(), join(home, CODING_JOBS_FOLDER)],
    accountHome,
  );
  // Coding jobs, on a Mac and on Linux: each one long-running job in an Atlas folder of its own
  // (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md), a Project folder's in a
  // side copy of it.
  const openCodeFolder = join(app.getPath("userData"), "coding-agent");
  const codingJobs =
    process.platform === "darwin" || process.platform === "linux"
      ? macCodingJobs({
          home,
          shell: shellOf(process.platform),
          boxShell: boxShellOf(process.platform),
          env: process.env,
          openCode: () =>
            installedOpenCode({
              folder: openCodeFolder,
              machine: thisMachine(),
              fetch: async (url) => new Uint8Array(await (await net.fetch(url)).arrayBuffer()),
              untar,
            }),
          box:
            process.platform === "linux"
              ? linuxJobBox({
                  home,
                  accountHome,
                  atlasFolders: [
                    app.getPath("userData"),
                    atlasHome(),
                    join(home, CODING_JOBS_FOLDER),
                  ].map(realOrAsIs),
                  programs: [realOrAsIs(openCodeFolder)],
                  filter: join(app.getPath("userData"), "coding-job-filter"),
                  arch: process.arch,
                })
              : {
                  around: ({ folder, agent, temp, project }) =>
                    hasSandboxExec()
                      ? {
                          program: "/usr/bin/sandbox-exec",
                          args: [
                            "-p",
                            jobBoxProfile({
                              // Not made yet when a job's start is checked.
                              folder: realOrAsIs(folder),
                              home,
                              accountHome,
                              atlasFolders: [app.getPath("userData"), atlasHome()].map(realOrAsIs),
                              programs: [realOrAsIs(openCodeFolder)],
                              temp: realpathSync(tmpdir()),
                              ownTemp: temp,
                              agent,
                              project,
                            }),
                          ],
                        }
                      : {
                          refused:
                            "This Mac has no sandbox-exec to seal a coding job in, so the job didn't start.",
                        },
                  holdsAll: false,
                },
          skills: codingSkillsFolder({
            packaged: app.isPackaged,
            resources: process.resourcesPath,
            app: app.getAppPath(),
          }),
          pushes: join(app.getPath("userData"), "coding-job-pushes"),
          stop: stopTree(process.platform),
          engine: () => readConnection()?.serverUrl ?? null,
          offLimits: offLimitsToJobs,
          ended: (job) => line.codingJobEnded(job),
        })
      : undefined;
  const clearAway = () => void codingJobs?.clearAway();
  clearAway();
  const clearing = codingJobs ? setInterval(clearAway, CLEAR_AWAY_EVERY_MS) : undefined;
  // The user's Project folders, which a coding job here starts from.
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
  const handlers = localApps(() => device, home, anywhere, commands, helper, {
    ...commandsShell.handlers,
    ...codingJobs?.handlers,
    ...projects,
  });
  const answerAsk = answerer(() => device.connectors, handlers);
  const connectors = localConnectors(
    {
      read: () => device,
      write: (next) => {
        writeThisDevice(next);
        device = next;
      },
      switched: () => line.switched(),
    },
    home,
    anywhere,
    helper,
    process.platform === "linux" ? savedFiles(home, openOnScreen) : undefined,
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
    open: webSocket,
    hello: () =>
      helloOf(device, { name, platform, timezone: zone.current() }, (folder) =>
        folderOpensNow({ home, folder, mayOpen: foldersOpen }),
      ),
    ready: () => codingJobs?.tellAgain(),
    codingJobHeard: (jobId) => codingJobs?.heard(jobId),
    answer: async (ask: DeviceAsk) => {
      pendingAsks += 1;
      try {
        return await answerAsk(ask);
      } catch (error) {
        if (error instanceof DeviceRefused && WITHHELD.has(error.code)) {
          // A send refused for Automation, not Full Disk Access, still means Messages needs the rep.
          const connector = CONNECTOR_OF[ask.method];
          if (isMacConnector(connector)) connectors.refusedBy(connector);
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
  // Going to sleep, both lines close, so the engine lets this Mac go at once and the cloud
  // computer browses from the cloud; asleep, locked or offline, the line may have died without
  // closing anyway: it is checked (`line.ts`).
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
    stop: () => {
      online.stop();
      zone.stop();
      line.stop();
      route?.stop();
      commandsShell.stopAll();
      clearInterval(clearing);
      codingJobs?.stopAll();
    },
    busy: () => pendingAsks > 0 || commandsShell.busy() || (codingJobs?.busy() ?? false),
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

/** A file or folder put on the rep's screen: in its own app, or selected in a Finder window. */
async function openOnScreen(real: string, how: FilesOpenParams["how"]): Promise<void> {
  if (how === "finder") {
    shell.showItemInFolder(real);
    return;
  }
  const problem = await shell.openPath(real);
  if (problem) throw new DeviceRefused("failed", `The Mac couldn't open it: ${problem}`);
}

/** Where a folder really is, as the box's profile names it; as given while it doesn't exist. */
function realOrAsIs(path: string): string {
  try {
    return realpathSync(path);
  } catch {
    return path;
  }
}

/** Unpacks a .tgz into a folder with macOS's own tar. */
function untar(archive: string, into: string): Promise<void> {
  return new Promise((resolve, reject) => {
    execFile("/usr/bin/tar", ["-xzf", archive, "-C", into], { windowsHide: true }, (error) =>
      error ? reject(error) : resolve(),
    );
  });
}

/** A real WebSocket (Node's own, in main) behind the line's port. */
function webSocket(url: string, protocols: string[], events: SocketEvents): LineSocket {
  const socket = new WebSocket(url, protocols);
  socket.onopen = () => events.open();
  socket.onmessage = (message) => {
    if (typeof message.data === "string") events.message(message.data);
  };
  // No `onerror`: a WebSocket's error is always followed by its close, which redials. A line that
  // dies with neither (asleep, a network change) is caught by the line's own checks (`line.ts`).
  socket.onclose = () => events.closed();
  return { send: (text) => socket.send(text), close: () => socket.close() };
}
