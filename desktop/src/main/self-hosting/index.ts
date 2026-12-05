// window.atlas.selfHosting (preload/edges/self-hosting.ts): setting Atlas up on this computer at
// its first launch, with the user's own environment (a full PATH, the app's ATLAS_HOME), the app's
// copy of the installer and the user's own Claude Code and Codex
// (docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md), and updating it
// with the same installer once the app has updated itself
// (docs/adr/2026-12-01-an-updated-mac-app-updates-the-self-hosted-atlas-it-runs-on.md).
import { execFile, spawn } from "node:child_process";
import { homedir } from "node:os";
import { join } from "node:path";
import { app, shell } from "electron";
import type { EngineClient } from "../../shared/engine-client";
import { type PlanName, runsHere } from "../../shared/self-hosting";
import { selfHostingEdge } from "../../preload/edges/self-hosting";
import { answer } from "../answer";
import { atlasHome } from "../atlas-home";
import { CLIENT_FILE, readConnection } from "../connection";
import { type Environment, loginEnvironment, withFullPath } from "../login-environment";
import { shellOf } from "../mac-commands/shell";
import { readCompatibility } from "../update-runtime";
import { sendToMainWindow } from "../windows";
import { engineUpdater, installDirOf, installedHere, updatedForFile } from "./engine-update";
import { offerEsoteriaApps, readEsoteriaApps } from "./esoteria-apps";
import { installer, installerPath } from "./installer";
import { download, installPlanProgram } from "./plan-installs";
import { planPrograms } from "./plan-programs";

const PLANS: readonly PlanName[] = ["claude", "chatgpt"];

/** A plan's name as the window sent it, which main checks before acting on it. */
function planNamed(value: unknown): PlanName {
  const found = PLANS.find((name) => name === value);
  if (!found) throw new Error("Atlas doesn't know that plan.");
  return found;
}

const log = (line: string) => console.info(line);

/** How long an update waits before it asks the engine, or about work on this computer, again. */
const PAUSE_MS = 5_000;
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

export interface SelfHosting {
  /** Whether the installer or a plan's program is working, so an app update never installs over
   * it. */
  busy(): boolean;
  /** Stops them: Atlas quitting. */
  stopAll(): void;
  /** Brings Atlas on this computer up to the app's version when it is older, once `busy` (the
   * app's other work) says nothing is working. */
  updateEngine(busy: () => boolean): void;
}

/** Answers window.atlas.selfHosting. */
export function answerSelfHosting(): SelfHosting {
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
      ? { releaseVersion: app.getVersion() }
      : { from: process.env["ATLAS_INSTALL_FROM"] }),
    log,
  });
  setUp.onChange((state) => sendToMainWindow(selfHostingEdge.part.onSetUp, state));
  const plans = planPrograms({
    home,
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
  let othersBusy: () => boolean = () => true;
  const engine = engineUpdater({
    appVersion: app.getVersion(),
    // client.json first: the login shell's environment is read only for a self-hosted Atlas.
    installedHere: async () =>
      runsHere(process.platform) &&
      readConnection()?.selfHosted === true &&
      installedHere({
        clientFile: CLIENT_FILE,
        installDir: installDirOf(await environment(), home, process.platform),
      }),
    engineVersion: async () => (await readCompatibility(readConnection()))?.version ?? null,
    updatedFor: updatedForFile(atlasHome()),
    busy: () => othersBusy() || plans.busy(),
    pause: () => new Promise((resolve) => setTimeout(resolve, PAUSE_MS)),
    overdue: () => new Promise((resolve) => setTimeout(resolve, MOST_UPDATE_MS)),
    installer: setUp,
    log,
  });
  engine.onChange((state) => sendToMainWindow(selfHostingEdge.part.onEngineUpdate, state));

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
    signInPlan: (_event, name: unknown) => plans.signIn(planNamed(name)),
    openPlanSignIn: (_event, name: unknown) => plans.openAgain(planNamed(name)),
    cancelPlanSignIn: (_event, name: unknown) => plans.cancel(planNamed(name)),
    engineUpdateNow: () => engine.state(),
    updateEngineAgain: () => {
      void engine.tryAgain();
    },
    skipEngineUpdate: () => engine.notNow(),
  });
  return {
    busy: () => setUp.busy() || plans.busy(),
    stopAll: () => {
      setUp.stopAll();
      plans.stopAll();
    },
    updateEngine: (busy) => {
      othersBusy = busy;
      void engine.start();
    },
  };
}
