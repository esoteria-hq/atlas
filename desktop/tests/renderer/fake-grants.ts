// A fake of this computer's permissions and onboarding behind window.atlas, and the apps Atlas
// reaches here.
import {
  type AtlasBridge,
  GRANT_KEYS,
  type GrantKey,
  type GrantState,
  type GrantStates,
  MAC_FOLDERS,
  type MacConnector,
  type MacConnectorState,
  type MacFileHere,
  type MacFolder,
  type ShownCanvas,
} from "../../src/preload/bridge";

export class FakeComputer {
  states: GrantStates = {
    mic: "prompt",
    accessibility: "prompt",
    input_monitoring: "prompt",
    screen_recording: "prompt",
    meeting_audio: "prompt",
    browser_calls: "prompt",
    folders: "prompt",
    full_disk_access: "prompt",
  };
  /** What asking for each permission turns it into; granted when not given. */
  answers: Partial<Record<GrantKey, GrantState>> = {};
  /** Every permission asked for, in order. */
  readonly asked: GrantKey[] = [];
  /** Every permission whose settings were opened, in order. */
  readonly opened: GrantKey[] = [];
  /** Every guided coach sequence started, in order. */
  readonly guided: GrantKey[][] = [];
  /** The user turns on what they open in System Settings (the preview's onboarding walks on). */
  turnsOnInSettings = false;
  /** While true, a read that names calls in the browser never answers, as one held by the
   * browsers' Automation does. */
  browserCallsHang = false;
  /** The permissions main found lost at launch. */
  lost: GrantKey[] = [];
  /** How many times the user let the lost ones go (Not now on Let Atlas back in). */
  lostLetGo = 0;
  onboarded: boolean;
  /** While true, finishing onboarding fails, as a server answering badly does. */
  finishRefused = false;
  /** Every file saved to Downloads. */
  readonly downloads: { name: string; bytes: number[] }[] = [];
  /** The saved copies main was asked to show in their folder. */
  readonly downloadsShown: string[] = [];
  /** The web pages handed to main to serve sealed. */
  readonly sealedPages: string[] = [];
  /** The origins each MCP App page was served with, in order. */
  readonly appOrigins: { connect: string[]; resource: string[] }[] = [];
  readonly sealedCanvases: ShownCanvas[] = [];
  readonly canvasPdfs: (ShownCanvas & { title: string })[] = [];
  /** The pages handed to main to open in the user's browser. */
  readonly linksOpened: string[] = [];
  /** The Drive files' links handed to main to open in the user's browser (Open in {app}). */
  readonly driveFilesOpened: string[] = [];
  /** The apps Atlas reaches on this Mac (none on Windows): none until a test adds them, so a test
   * of the engine's connectors sees only theirs. */
  macApps: MacConnectorState[] = [];
  /** Routing the cloud computer's browsing through this Mac: off until switched; null for a
   * computer that isn't a Mac. */
  macRoute: boolean | null = null;
  /** This Mac's Glances switch: off until switched; null for a computer that isn't a Mac. */
  glances: boolean | null = null;
  /** Custom blocked apps/hosts and temporary pause timestamp for Glances. */
  glancePrivacy = {
    apps: [] as string[],
    hosts: [] as string[],
    pausedUntil: null as number | null,
  };
  /** What the window had the Glances waiting on this Mac do (Forget everything): "held" (sending
   * stopped and the outbox emptied) and "released"; a test may add its engine's steps between. */
  glanceSteps: string[] = [];
  /** The step on the Glances that main fails (its answer rejects), if any. */
  glanceStepFails: "held" | "released" | null = null;
  /** Apps macOS won't let Atlas into once switched on, until `allowMac`. */
  readonly macRefuses = new Set<MacConnector>();
  /** Files' folders macOS won't let Atlas into while Files and the folder are on. */
  readonly macFolderRefuses = new Set<MacFolder>();
  /** Files' folders the user left out. */
  macFoldersOff: MacFolder[] = [];
  /** Files on this Mac a chat card can show, by the path Atlas named. */
  readonly macFiles = new Map<string, MacFileHere>();
  /** What each Mac file holds, for its preview; one not here can't be read. */
  readonly macFileBytes = new Map<string, Uint8Array>();
  /** Every Mac file a card opened, and how, in order. */
  readonly macFilesOpened: [string, "app" | "finder"][] = [];
  /** Every app whose System Settings page was opened, in order. */
  readonly macSettingsOpened: MacConnector[] = [];
  /** How many times the user reopened Atlas. */
  reopened = 0;
  /** How many times the permission checklist reopened Atlas. */
  grantsReopened = 0;
  private readonly lostListeners = new Set<() => void>();

  constructor({ onboarded = true }: { onboarded?: boolean } = {}) {
    this.onboarded = onboarded;
  }

  allowAll(): void {
    this.states = {
      mic: "granted",
      accessibility: "granted",
      input_monitoring: "granted",
      screen_recording: "granted",
      meeting_audio: "granted",
      browser_calls: "granted",
      folders: "granted",
      full_disk_access: "granted",
    };
  }

  /** Main finds permissions lost while Atlas runs, and tells the window. */
  findLost(lost: GrantKey[]): void {
    this.lost = lost;
    for (const listener of this.lostListeners) listener();
  }

  /** macOS now lets Atlas into the app. */
  allowMac(connector: MacConnector): void {
    this.macRefuses.delete(connector);
    this.setMac(connector, {});
  }

  /** Files, with its four folders, among the apps here. */
  addFiles({ on = false }: { on?: boolean } = {}): void {
    this.macApps.push({ connector: "mac_files", on, needsPermission: false });
    this.setMac("mac_files", {});
  }

  private setMac(connector: MacConnector, change: Partial<MacConnectorState>): MacConnectorState[] {
    this.macApps = this.macApps.map((app) => {
      if (app.connector !== connector) return app;
      const on = change.on ?? app.on;
      if (connector !== "mac_files") {
        return { connector, on, needsPermission: on && this.macRefuses.has(connector) };
      }
      const folders = MAC_FOLDERS.map((folder) => {
        const left = !this.macFoldersOff.includes(folder);
        return {
          folder,
          on: left,
          needsPermission: on && left && this.macFolderRefuses.has(folder),
        };
      });
      const refused = this.macRefuses.has(connector) || folders.some((f) => f.needsPermission);
      return { connector, on, needsPermission: on && refused, folders };
    });
    return this.macApps.map((app) => ({ ...app }));
  }

  get bridge(): Pick<
    AtlasBridge,
    "grants" | "onboarding" | "files" | "pages" | "canvases" | "mac" | "links"
  > {
    return {
      links: {
        open: (link) => {
          this.linksOpened.push(link);
        },
        openDriveFile: (link) => {
          this.driveFilesOpened.push(link);
        },
      },
      mac: {
        read: async () => this.macApps.map((app) => ({ ...app })),
        readQuietly: async () => this.macApps.map((app) => ({ ...app })),
        switchOn: async (connector) => this.setMac(connector, { on: true }),
        switchOff: async (connector) => this.setMac(connector, { on: false }),
        switchFolder: async (folder, on) => {
          const off = this.macFoldersOff.filter((f) => f !== folder);
          this.macFoldersOff = on ? off : [...off, folder];
          return this.setMac("mac_files", {});
        },
        openSettings: async (connector) => {
          this.macSettingsOpened.push(connector);
        },
        reopen: async () => {
          this.reopened += 1;
        },
        file: async (path) => this.macFiles.get(path) ?? null,
        openFile: async (path, how) => {
          if (!this.macFiles.has(path)) return false;
          this.macFilesOpened.push([path, how]);
          return true;
        },
        readFile: async (path) => {
          const here = this.macFiles.get(path);
          const data = this.macFileBytes.get(path);
          return here && data ? { name: here.name, size: data.length, data } : null;
        },
        route: async () => this.macRoute,
        switchRoute: async (on) => {
          if (this.macRoute === null) return null;
          this.macRoute = on;
          return on;
        },
        glances: async () => this.glances,
        switchGlances: async (on) => {
          if (this.glances === null) return null;
          this.glances = on;
          return on;
        },
        holdGlances: async () => {
          if (this.glanceStepFails === "held") throw new Error("Main couldn't hold the Glances.");
          this.glanceSteps.push("held");
        },
        releaseGlances: async () => {
          if (this.glanceStepFails === "released")
            throw new Error("Main couldn't let the Glances go.");
          this.glanceSteps.push("released");
        },
        glancePrivacy: async () => ({
          apps: [...this.glancePrivacy.apps],
          hosts: [...this.glancePrivacy.hosts],
          pausedUntil: this.glancePrivacy.pausedUntil,
        }),
        setGlanceBlocked: async (apps, hosts) => {
          this.glancePrivacy = { ...this.glancePrivacy, apps: [...apps], hosts: [...hosts] };
          return { ...this.glancePrivacy };
        },
        pauseGlances: async (minutes) => {
          this.glancePrivacy = {
            ...this.glancePrivacy,
            pausedUntil: minutes && minutes > 0 ? Date.now() + minutes * 60_000 : null,
          };
          return { ...this.glancePrivacy };
        },
      },
      grants: {
        read: async (keys = GRANT_KEYS) => {
          if (this.browserCallsHang && keys.includes("browser_calls"))
            return new Promise<never>(() => {});
          const named = (key: GrantKey) => (keys.includes(key) ? this.states[key] : "unknown");
          return Object.fromEntries(GRANT_KEYS.map((key) => [key, named(key)])) as GrantStates;
        },
        ask: async (key) => {
          this.asked.push(key);
          this.states = { ...this.states, [key]: this.answers[key] ?? "granted" };
          return this.states[key];
        },
        openSettings: async (key) => {
          this.opened.push(key);
          if (this.turnsOnInSettings) this.states = { ...this.states, [key]: "granted" };
        },
        guide: async (keys) => {
          this.guided.push([...keys]);
          if (this.turnsOnInSettings) {
            const patch: Partial<GrantStates> = {};
            for (const key of keys) patch[key] = "granted";
            this.states = { ...this.states, ...patch };
          }
        },
        reopen: async () => {
          this.grantsReopened += 1;
        },
        lost: async () => [...this.lost],
        letLostGo: async () => {
          this.lostLetGo += 1;
          this.lost = [];
        },
        onLost: (listener) => {
          this.lostListeners.add(listener);
          return () => this.lostListeners.delete(listener);
        },
      },
      files: {
        saveToDownloads: async (name, bytes) => {
          this.downloads.push({ name, bytes: [...bytes] });
          return `/Users/you/Downloads/${name}`;
        },
        showDownload: async (path) => {
          this.downloadsShown.push(path);
          return true;
        },
      },
      pages: {
        serve: async (html) => {
          this.sealedPages.push(html);
          return `atlas-page://page-${this.sealedPages.length}/`;
        },
        serveApp: async (html, origins) => {
          this.sealedPages.push(html);
          this.appOrigins.push(origins);
          return `atlas-page://page-${this.sealedPages.length}/`;
        },
      },
      canvases: {
        serve: async (canvas) => {
          this.sealedCanvases.push(canvas);
          return `atlas-page://canvas-${this.sealedCanvases.length}/`;
        },
        savePdf: async (canvas) => {
          this.canvasPdfs.push(canvas);
          return `/Users/you/Downloads/${canvas.title}.pdf`;
        },
      },
      onboarding: {
        isFinished: async () => this.onboarded,
        finish: async () => {
          if (this.finishRefused) throw new Error("The server answered 500.");
          this.onboarded = true;
        },
      },
    };
  }
}
