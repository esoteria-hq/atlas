// window.atlas.selfHosting: setting Atlas up on this computer at its first launch
// (docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md), and updating it
// once the app has updated itself
// (docs/adr/2026-12-01-an-updated-mac-app-updates-the-self-hosted-atlas-it-runs-on.md).
import { execFile, spawn } from "node:child_process";
import { homedir } from "node:os";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { app, shell } from "electron";
import type { EngineClient } from "../../shared/engine-client";
import { isCommitSha, type PlanName, runsHere } from "../../shared/self-hosting";
import { selfHostingEdge } from "../../preload/edges/self-hosting";
import { answer } from "../answer";
import { atlasHome } from "../atlas-home";
import { CLIENT_FILE, readConnection } from "../connection";
import { type Environment, loginEnvironment, withFullPath } from "../login-environment";
import { shellOf } from "../mac-commands/shell";
import { installedStamp, readCompatibility } from "../update-runtime";
import { sendToMainWindow } from "../windows";
import {
  engineUpdater,
  installDirOf,
  installedHere,
  resolveInstalledHere,
  updatedForFile,
} from "./engine-update";
import { offerEsoteriaApps, readEsoteriaApps } from "./esoteria-apps";
import { installer, installerPath } from "./installer";
import { download, installPlanProgram } from "./plan-installs";
import { planPrograms } from "./plan-programs";
import { isInstalledProfileUrl, type LocalProfilesManager } from "../local-profiles";
import { signInHere } from "./sign-in-here";
import { checkSignIn } from "../sign-in";

const PLANS: readonly PlanName[] = ["claude", "chatgpt"];

function planNamed(value: unknown): PlanName {
  const found = PLANS.find((name) => name === value);
  if (!found) throw new Error("Atlas doesn't know that plan.");
  return found;
}

const log = (line: string) => console.info(line);

/** How long an update may run before it is stopped as stalled: a first install, with Python and
 * every package to download, takes a few minutes. */
const MOST_UPDATE_MS = 15 * 60_000;

function installerScript(): string {
  return installerPath({
    platform: process.platform,
    packaged: app.isPackaged,
    resources: process.resourcesPath,
    appPath: app.getAppPath(),
  });
}

/** Where the app carries the IDs of Esoteria's desktop apps: its resources once packaged, in
 * development where scripts/package-desktop.mjs writes them, if a developer's build made any. */
function esoteriaAppsFile(): string {
  return app.isPackaged
    ? join(process.resourcesPath, "esoteria-apps.json")
    : join(app.getAppPath(), "dist", "identity", "esoteria-apps.json");
}

/** Offers the IDs of Esoteria's desktop apps this build carries to the Self-hosted Atlas main's own
 * socket reaches. */
export function offerEsoteriaAppsOver(engine: EngineClient): void {
  offerEsoteriaApps({
    engine,
    apps: readEsoteriaApps(esoteriaAppsFile()),
    connection: () => readConnection(),
    log: (line) => console.warn(line),
  });
}

interface DesktopUpdateFeed {
  state(): { phase: string; available: boolean; targetBuild: string | null };
  onState(listener: () => void): () => void;
}

export interface SelfHosting {
  /** Whether the installer or a plan's program is working, so an app update never installs over
   * it. */
  busy(): boolean;
  stopAll(): void;
  /** Brings Atlas on this computer up to the app's version when it is older, prewarms verified
   * desktop updates before restart, and wakes sockets once the update completes. */
  startEngineUpdates(
    busy: () => boolean,
    deviceLine: Promise<{ check(): void }>,
    keysEngine: { reachable(): void },
    signIn: { check(connection: ReturnType<typeof readConnection>): Promise<string> },
    updates: DesktopUpdateFeed,
  ): void;
}

export function answerSelfHosting(profiles?: LocalProfilesManager): SelfHosting {
  const home = homedir();
  let login: Promise<Environment> | null = null;
  const environment = async (): Promise<Environment> => {
    // A Windows app gets the user's whole environment from Explorer; a Mac app opened from the
    // Dock gets launchd's short one.
    if (process.platform === "win32") return { ...process.env, ATLAS_HOME: atlasHome() };
    login ??= loginEnvironment(shellOf(process.platform), process.env, home);
    return { ...withFullPath(await login, home), ATLAS_HOME: atlasHome() };
  };
  const setUp = installer({
    script: installerScript,
    environment,
    apps: readEsoteriaApps(esoteriaAppsFile()),
    ...(app.isPackaged
      ? { releaseCommit: installedStamp()?.commit ?? null }
      : process.env["ATLAS_INSTALL_FROM"] !== undefined
        ? { from: process.env["ATLAS_INSTALL_FROM"] }
        : {}),
    log,
  });
  setUp.onChange((state) => sendToMainWindow(selfHostingEdge.part.onSetUp, state));
  const plans = planPrograms({
    home,
    atlasHome: atlasHome(),
    root: "/",
    environment,
    install: (name, env) =>
      installPlanProgram(name, {
        home,
        computer: `${process.platform}-${process.arch}`,
        download,
        run: (program, args) =>
          new Promise((resolve) => {
            const child = spawn(program, [...args], {
              env,
              cwd: home,
              stdio: "ignore",
              windowsHide: true,
            });
            child.on("error", () => resolve(null));
            child.on("close", resolve);
          }),
      }),
    open: (url) => shell.openExternal(url),
    log,
  });
  const checkInstalledHere = (): Promise<boolean> =>
    runsHere(process.platform)
      ? resolveInstalledHere({
          clientFile: CLIENT_FILE,
          env: process.env,
          home,
          platform: process.platform,
          loginEnv: environment,
        })
      : Promise.resolve(false);
  let othersBusy: () => boolean = () => true;
  let updateReady: (() => Promise<void>) | undefined;
  let updateDone: (() => void) | undefined;
  let prewarmEpoch = 0;
  let lastPrewarmCommit: string | null = null;
  const updatedFor = updatedForFile(atlasHome());
  const fastInstallDir = installDirOf(process.env, home, process.platform);
  const initialChecking =
    runsHere(process.platform) &&
    installedHere({ clientFile: CLIENT_FILE, installDir: fastInstallDir }) &&
    updatedFor.read() !== app.getVersion();
  const engine = engineUpdater({
    appVersion: app.getVersion(),
    installedHere: checkInstalledHere,
    engineVersion: async () => (await readCompatibility(readConnection()))?.version ?? null,
    updatedFor,
    initialChecking,
    ready: () => updateReady?.() ?? Promise.resolve(),
    busy: () => othersBusy() || plans.busy(),
    overdue: () =>
      new Promise((resolve) => {
        setTimeout(resolve, MOST_UPDATE_MS).unref();
      }),
    installer: setUp,
    onUpdated: () => updateDone?.(),
    log,
  });
  engine.onChange((state) => sendToMainWindow(selfHostingEdge.part.onEngineUpdate, state));
  const backIn = signInHere({
    platform: process.platform,
    connection: () => readConnection(),
    installDir: async () => installDirOf(await environment(), home, process.platform),
    installedHere: (installDir) =>
      installedHere({ clientFile: CLIENT_FILE, installDir }) ||
      (profiles !== undefined &&
        isInstalledProfileUrl(readConnection()?.serverUrl ?? "", installDir, profiles)),
    profileHasKey: () => {
      const dir = profiles?.activeProfileTarget()?.dir ?? atlasHome();
      return existsSync(join(dir, "token.sha256"));
    },
    check: (connection) => checkSignIn(connection),
    run: async (program, args) => {
      const target = profiles?.activeProfileTarget() ?? null;
      const dir = target?.dir ?? atlasHome();
      const env = { ...(await environment()), ATLAS_HOME: dir, PYTHONUTF8: "1" };
      const code = await new Promise<number | null>((resolve) => {
        const child = spawn(program, [...args], {
          env,
          cwd: dir,
          stdio: "ignore",
          windowsHide: true,
        });
        child.on("error", () => resolve(null));
        child.on("close", resolve);
      });
      if (code === 0 && target && profiles) profiles.syncSignedInClient();
      return code;
    },
  });

  answer(selfHostingEdge, {
    setUpNow: () => setUp.state(),
    setUp: () => {
      if (!runsHere(process.platform)) throw new Error("Atlas can't run on this computer itself.");
      return setUp.run();
    },
    getAppleTools: () =>
      new Promise<void>((resolve) => {
        // macOS shows its own box offering the tools; this returns once it is asked.
        execFile("xcode-select", ["--install"], { windowsHide: true }, () => resolve());
      }),
    plan: (_event, name: unknown) => plans.check(planNamed(name)),
    installPlan: (_event, name: unknown) => plans.install(planNamed(name)),
    updatePlan: (_event, name: unknown) => plans.update(planNamed(name)),
    signInPlan: (_event, name: unknown, folder: unknown) =>
      plans.signIn(planNamed(name), folder === "atlas" ? "atlas" : "program"),
    openPlanSignIn: (_event, name: unknown) => plans.openAgain(planNamed(name)),
    cancelPlanSignIn: (_event, name: unknown) => plans.cancel(planNamed(name)),
    engineUpdateNow: () => engine.state(),
    updateEngineAgain: () => {
      void engine.tryAgain();
    },
    skipEngineUpdate: () => engine.notNow(),
    signsInHere: () => backIn.offered(),
    signInHere: async () => {
      const outcome = await backIn.signIn();
      log(`[self-hosting] Sign in on this computer: ${outcome}`);
      return outcome;
    },
  });
  const prewarmEngine = (commit: string) => {
    if (!isCommitSha(commit)) return;
    if (!runsHere(process.platform)) return;
    if (!app.isPackaged && !process.env["ATLAS_INSTALL_FROM"]) return;
    if (lastPrewarmCommit === commit) return;
    lastPrewarmCommit = commit;
    const epoch = ++prewarmEpoch;
    void checkInstalledHere().then((here) => {
      if (!here || epoch !== prewarmEpoch) return;
      void setUp.prewarm(commit);
    });
  };
  const stopPrewarm = () => {
    prewarmEpoch += 1;
    lastPrewarmCommit = null;
    setUp.stopPrewarm();
  };

  app.on("before-quit", stopPrewarm);

  return {
    busy: () => setUp.busy() || plans.busy(),
    stopAll: () => {
      prewarmEpoch += 1;
      lastPrewarmCommit = null;
      setUp.stopAll();
      plans.stopAll();
      void profiles?.stopOnQuit();
    },
    startEngineUpdates: (busy, deviceLine, keysEngine, signIn, updates) => {
      const sync = () => {
        const updateState = updates.state();
        if (updateState.phase === "ready" && updateState.available && updateState.targetBuild) {
          prewarmEngine(updateState.targetBuild);
        } else if (updateState.phase === "verifying" || updateState.phase === "installing") {
          stopPrewarm();
        }
      };
      updates.onState(sync);
      sync();
      othersBusy = busy;
      updateReady = () => deviceLine.then(() => undefined);
      updateDone = () => {
        keysEngine.reachable();
        void deviceLine.then((line) => line.check());
        void signIn
          .check(readConnection())
          .then((v) => v === "signed-in" && keysEngine.reachable());
      };
      void engine.start();
    },
  };
}
