// window.atlas.mac: the apps and files Atlas reaches on this Mac, routing and Glances. Main
// answers in main/device/local-connectors.ts, main/mac-route/index.ts, main/device/index.ts and
// main/glances/index.ts (`answerGlanceHolds`).
import type {
  MacConnector,
  MacConnectorState,
  MacFileBytes,
  MacFileHere,
  MacFolder,
} from "../bridge";
import type { FilesOpenParams } from "../../contract/generated";
import { edge, invoke } from "../edge";

export interface GlancePrivacy {
  apps: string[];
  hosts: string[];
  pausedUntil: number | null;
}

declare module "../bridge" {
  interface AtlasBridge {
    /** The apps Atlas reaches on this Mac (none off a Mac), switched on and off by the user. */
    mac: {
      read(): Promise<MacConnectorState[]>;
      /** As `read`, but never a check that may bring up macOS's prompt (Files' folders): what
       * Settings' This Mac shows. */
      readQuietly(): Promise<MacConnectorState[]>;
      /** Switches it on here; macOS may ask the user to allow Atlas in. Resolves with every app. */
      switchOn(connector: MacConnector): Promise<MacConnectorState[]>;
      switchOff(connector: MacConnector): Promise<MacConnectorState[]>;
      /** Leaves one of Files' folders in or out; macOS may ask the user to allow Atlas into it. */
      switchFolder(folder: MacFolder, on: boolean): Promise<MacConnectorState[]>;
      /** Opens the System Settings page where macOS lets Atlas into it. */
      openSettings(connector: MacConnector): Promise<void>;
      /** Quits and opens Atlas again, so Full Disk Access granted while it ran takes hold. */
      reopen(): Promise<void>;
      /** A file or folder Atlas named in chat, when it is on this Mac and Atlas may reach it; null
       * when it isn't (it is on another computer, or gone). */
      file(path: string): Promise<MacFileHere | null>;
      /** Opens it in its own app, or shows it in Finder: whether it could. */
      openFile(path: string, how: FilesOpenParams["how"]): Promise<boolean>;
      /** Its bytes for a preview, when it is here, Atlas may reach it and it is small enough; null
       * otherwise (then it opens in its own app). */
      readFile(path: string): Promise<MacFileBytes | null>;
      /** Whether the cloud computer's browsing goes through this Mac's connection (off until
       * switched on, for this Mac alone); null off a Mac, which has no such switch. */
      route(): Promise<boolean | null>;
      /** Switches routing the cloud computer's browsing through this Mac on or off: resolves with
       * whether it is on now (null off a Mac). */
      switchRoute(on: boolean): Promise<boolean | null>;
      /** Whether Glances is on for this computer (on a Mac unless switched off, on a PC once
       * switched on): Atlas reads the text of the window in front as the user moves between apps
       * and pages. Null off a Mac or a PC. */
      glances(): Promise<boolean | null>;
      /** Switches Glances on or off for this computer: resolves with whether it is on now (null
       * off a Mac or a PC). */
      switchGlances(on: boolean): Promise<boolean | null>;
      /** Forget everything, before the engine forgets: stops sending the Glances waiting on this
       * computer, deletes them, and keeps none taken until `releaseGlances`. */
      holdGlances(): Promise<void>;
      /** Once the engine has forgotten, or failed to: Glances are kept and sent again. */
      releaseGlances(): Promise<void>;
      /** Custom blocked apps/sites and active temporary pause timestamp (epoch ms or null). */
      glancePrivacy(): Promise<GlancePrivacy>;
      /** Replace the custom Glances blocklist for this computer; returns the saved state. */
      setGlanceBlocked(apps: string[], hosts: string[]): Promise<GlancePrivacy>;
      /** Temporarily pause Glances for `minutes` (or pass null / 0 to resume now). */
      pauseGlances(minutes: number | null): Promise<GlancePrivacy>;
    };
  }
}

export const macEdge = edge("mac", {
  read: invoke("atlas:mac-connectors"),
  readQuietly: invoke("atlas:mac-connectors-quietly"),
  switchOn: invoke("atlas:mac-switch-on", 1),
  switchOff: invoke("atlas:mac-switch-off", 1),
  switchFolder: invoke("atlas:mac-switch-folder", 2),
  openSettings: invoke("atlas:mac-settings", 1),
  reopen: invoke("atlas:mac-reopen"),
  file: invoke("atlas:mac-file", 1),
  openFile: invoke("atlas:mac-open-file", 2),
  readFile: invoke("atlas:mac-read-file", 1),
  route: invoke("atlas:mac-route"),
  switchRoute: invoke("atlas:mac-route-switch", 1),
  glances: invoke("atlas:mac-glances"),
  switchGlances: invoke("atlas:mac-glances-switch", 1),
  holdGlances: invoke("atlas:mac-glances-hold"),
  releaseGlances: invoke("atlas:mac-glances-release"),
  glancePrivacy: invoke("atlas:mac-glances-privacy"),
  setGlanceBlocked: invoke("atlas:mac-glances-blocked", 2),
  pauseGlances: invoke("atlas:mac-glances-pause", 1),
});
