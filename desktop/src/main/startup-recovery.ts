// When a launch counts as started or failed, and the could-not-start window's page and keys; its
// Electron side is startup-window.ts.
import type { UpdateState } from "../preload/bridge";
import { escapeHtml } from "./escape-html";
import { HAIR_2, INK, INK_2, INK_3, PAPER, PAPER_2 } from "./paper";
import type { GoneDetails } from "./renderer-recovery";
import type { Build, Startups } from "./startups";
import type { UpdateRuntime } from "./update-runtime";

/** How long the main window may take to mount once made: React mounts in a second or two, so a
 * minute leaves a slow Mac at login, busy with every other app starting, many times that. */
export const MOUNT_LIMIT_MS = 60_000;
/** How long the window stays up after mounting before the launch counts as started. */
export const STEADY_MS = 10_000;
/** Deaths of the page before the launch started that fail it; one is reloaded as any death is. */
export const DEATHS_BEFORE_FAILING = 2;
/** The page's keys are links to this scheme, which the window's navigation hands to `act`: the
 * page runs no script, and window-guards.ts opens only web and mail links. */
export const ACTION_SCHEME = "atlas-recovery";
/** ERR_ABORTED: a load another load replaced (a reload), not a failure. */
const ABORTED = -3;

const ACTIONS = ["update", "download", "copy", "quit"] as const;
type Action = (typeof ACTIONS)[number];

export type UpdatesPort = Pick<UpdateRuntime, "state" | "onState" | "installAtFailedStart">;

export interface StartupPorts {
  version: string;
  /** This build's commit; null for a build without one (development), which is never kept. */
  build: string | null;
  /** Electron's, Chrome's and the system's versions, for Copy details. */
  about: string;
  startups: { read(): Startups; started(build: Build): void; couldNotStart(build: Build): void };
  /** Where `build`'s installer is published, or null when it can't be linked. */
  download(build: Build): string | null;
  /** Shows the window with `html`, opening it when it isn't open. */
  show(html: string): void;
  /** Hides the main window, which the could-not-start window stands in for. */
  hideMain(): void;
  copy(text: string): void;
  open(url: string): void;
  quit(): void;
  log(line: string): void;
}

export interface LoadFailure {
  code: number;
  description: string;
  url: string;
  mainFrame: boolean;
}

export interface StartupGuard {
  /** The main window was made: it has MOUNT_LIMIT_MS to mount. */
  opened(): void;
  /** The main window's page mounted (`window.atlas.mainWindow.started`). */
  mounted(): void;
  loadFailed(failure: LoadFailure): void;
  gone(details: GoneDetails): void;
  /** Main threw while starting. */
  threw(error: unknown): void;
  useUpdates(updates: UpdatesPort): void;
  /** Whether this launch failed to start, and the window stands in for the main window. */
  failed(): boolean;
  /** Atlas is quitting: nothing from now on fails or starts the launch. */
  stop(): void;
  /** Carries out the key the page navigated to; false when `url` is no key of the page. */
  act(url: string): Promise<boolean>;
  /** Brings the window back once the launch failed (the Dock, a second launch, the tray). */
  showAgain(): void;
}

interface Failure {
  reason: string;
  detail: string;
}

type Launch =
  | { kind: "watching"; deaths: string[]; timer?: ReturnType<typeof setTimeout>; mounted: boolean }
  | { kind: "started" }
  | { kind: "failed"; failure: Failure; note: string | null; copied: boolean; shown: string }
  | { kind: "stopped" };

type Offer =
  | { kind: "update"; version: string }
  | { kind: "downloading"; version: string; percent: number | null }
  | { kind: "installing"; version: string }
  | { kind: "checking" }
  | { kind: "download"; version: string; link: string }
  | { kind: "none" };

export function startupGuard(ports: StartupPorts): StartupGuard {
  // Read once at launch: this launch is kept only once it started or failed.
  const { lastStarted } = ports.startups.read();
  const thisBuild = ports.build ? { version: ports.version, commit: ports.build } : null;
  let launch: Launch = { kind: "watching", deaths: [], mounted: false };
  let updates: UpdatesPort | null = null;

  const offer = () => offerFor({ state: updates?.state() ?? null, lastStarted, ports });
  const render = () => {
    if (launch.kind !== "failed") return;
    const page = recoveryPage({ ...launch, offer: offer(), version: ports.version });
    if (page === launch.shown) return;
    launch.shown = page;
    ports.show(page);
  };
  const keep = (what: string, write: () => void) => {
    try {
      write();
    } catch (error) {
      ports.log(`[startup] couldn't keep ${what}: ${String(error)}`);
    }
  };
  const fail = (failure: Failure) => {
    if (launch.kind !== "watching") return;
    clearTimeout(launch.timer);
    launch = { kind: "failed", failure, note: null, copied: false, shown: "" };
    ports.log(`[startup] Atlas couldn't start: ${failure.reason}\n${failure.detail}`);
    if (thisBuild)
      keep("the version that couldn't start", () => ports.startups.couldNotStart(thisBuild));
    ports.hideMain();
    render();
  };
  const started = () => {
    if (launch.kind !== "watching") return;
    launch = { kind: "started" };
    if (thisBuild) keep("the version that started", () => ports.startups.started(thisBuild));
  };
  const details = (failure: Failure) =>
    [
      `Atlas ${ports.version}${ports.build ? ` (${ports.build.slice(0, 12)})` : ""} couldn't start.`,
      failure.reason,
      failure.detail,
      "",
      ports.about,
      lastStarted
        ? `Last version that started on this computer: ${lastStarted.version} (${lastStarted.commit.slice(0, 12)})`
        : "No version has started on this computer before.",
    ].join("\n");
  const carryOut = async (action: Action, failed: Extract<Launch, { kind: "failed" }>) => {
    const now = offer();
    switch (action) {
      case "update":
        if (now.kind !== "update" || !updates) return;
        failed.note = await updates.installAtFailedStart();
        render();
        return;
      case "download":
        if (now.kind === "download") ports.open(now.link);
        return;
      case "copy":
        ports.copy(details(failed.failure));
        failed.copied = true;
        render();
        return;
      case "quit":
        ports.quit();
        return;
      default:
        return action satisfies never;
    }
  };

  return {
    opened: () => {
      if (launch.kind !== "watching" || launch.timer !== undefined) return;
      launch.timer = setTimeout(
        () => fail({ reason: "Atlas's window didn't open.", detail: notMounted() }),
        MOUNT_LIMIT_MS,
      );
    },
    mounted: () => {
      if (launch.kind !== "watching" || launch.mounted) return;
      clearTimeout(launch.timer);
      launch.mounted = true;
      launch.timer = setTimeout(started, STEADY_MS);
    },
    loadFailed: ({ code, description, url, mainFrame }) => {
      if (!mainFrame || code === ABORTED) return;
      fail({ reason: "Atlas's window couldn't load.", detail: `${description} (${code}) ${url}` });
    },
    gone: ({ reason, exitCode }) => {
      if (launch.kind !== "watching" || reason === "clean-exit") return;
      launch.deaths.push(`Its page stopped: ${reason}, exit code ${exitCode}.`);
      if (launch.deaths.length < DEATHS_BEFORE_FAILING) return;
      const detail = launch.deaths.join("\n");
      fail({ reason: "Atlas's window closed unexpectedly as it opened.", detail });
    },
    threw: (error) => {
      const detail = error instanceof Error ? (error.stack ?? error.message) : String(error);
      fail({ reason: "Atlas hit an error while starting.", detail });
    },
    useUpdates: (next) => {
      updates = next;
      next.onState(render);
    },
    failed: () => launch.kind === "failed",
    stop: () => {
      if (launch.kind === "watching") clearTimeout(launch.timer);
      if (launch.kind !== "failed") launch = { kind: "stopped" };
    },
    act: async (url) => {
      const name = url.startsWith(`${ACTION_SCHEME}:`) ? url.slice(ACTION_SCHEME.length + 1) : "";
      const action = ACTIONS.find((each) => each === name);
      if (!action || launch.kind !== "failed") return false;
      await carryOut(action, launch);
      return true;
    },
    showAgain: () => {
      if (launch.kind === "failed" && launch.shown) ports.show(launch.shown);
    },
  };
}

const notMounted = () =>
  `Its page didn't open within ${MOUNT_LIMIT_MS / 1000} seconds. Its script may have failed as it loaded.`;

/** A newer version first, then the last version that started here, else nothing to offer. */
function offerFor({
  state,
  lastStarted,
  ports,
}: {
  state: UpdateState | null;
  lastStarted: Build | null;
  ports: Pick<StartupPorts, "version" | "download">;
}): Offer {
  const newer = state?.available ? state.latest : null;
  if (state && newer) {
    const phase = state.phase ?? "idle";
    switch (phase) {
      case "ready":
        return { kind: "update", version: newer };
      case "downloading":
        return { kind: "downloading", version: newer, percent: state.progress ?? null };
      case "verifying":
      case "installing":
        return { kind: "installing", version: newer };
      case "idle":
      case "checking":
      case "failed":
        break;
      default:
        return phase satisfies never;
    }
  }
  if (state?.phase === "checking") return { kind: "checking" };
  const link =
    lastStarted && lastStarted.version !== ports.version ? ports.download(lastStarted) : null;
  return lastStarted && link
    ? { kind: "download", version: lastStarted.version, link }
    : { kind: "none" };
}

const key = ({ action, label, primary }: { action: Action; label: string; primary: boolean }) =>
  `<a class="btn${primary ? " primary" : ""}" href="${ACTION_SCHEME}:${action}">${escapeHtml(label)}</a>`;

/** What the offer says, and its key. */
function offered(offer: Offer): { words: string; key: string } {
  switch (offer.kind) {
    case "update":
      return {
        words: `Atlas ${offer.version} is ready to install, and may fix this.`,
        key: key({ action: "update", label: `Update to ${offer.version}`, primary: true }),
      };
    case "downloading": {
      const percent = offer.percent === null ? "" : ` (${Math.floor(offer.percent / 10) * 10}%)`;
      return {
        words: `Downloading Atlas ${offer.version}${percent}. Update shows here once it's ready.`,
        key: "",
      };
    }
    case "installing":
      return {
        words: `Installing Atlas ${offer.version}. Atlas opens again when it's done.`,
        key: "",
      };
    case "checking":
      return { words: "Checking for a newer version of Atlas…", key: "" };
    case "download":
      return {
        words: `Atlas ${offer.version} started on this computer before. Download it and install it to go back.`,
        key: key({ action: "download", label: `Download Atlas ${offer.version}`, primary: true }),
      };
    case "none":
      return {
        words:
          "Quit Atlas and open it again. If it still doesn't start, copy the details into a bug report.",
        key: "",
      };
    default:
      return offer satisfies never;
  }
}

/** The colours, light from Atlas's paper and ink, dark the same turned over. */
const STYLE = `:root{color-scheme:light dark;--page:${PAPER};--card:${PAPER_2};--ink:${INK};--ink-2:${INK_2};--ink-3:${INK_3};--hair:${HAIR_2};--well:${PAPER};--key:${PAPER_2};--key-ink:${INK_2};--yes:${INK};--yes-ink:${PAPER_2}}
@media (prefers-color-scheme:dark){:root{--page:${INK};--card:#1d1c23;--ink:${PAPER};--ink-2:#c9c7cf;--ink-3:#8e8b97;--hair:rgba(243,242,244,.08);--well:${INK};--key:#2a2931;--key-ink:#e4e3e8;--yes:${PAPER};--yes-ink:${INK}}}
html{height:100%}
html,body{margin:0;background:var(--page);color:var(--ink)}
body{min-height:100%;font:14px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;padding:28px;box-sizing:border-box;display:flex;align-items:center;justify-content:center}
main{width:100%;max-width:760px;box-sizing:border-box;display:flex;flex-direction:column;align-items:center;gap:8px;text-align:center;background:var(--card);border-radius:16px;box-shadow:inset 0 0 0 1px var(--hair);padding:40px 24px}
h1{margin:0;font-size:17px;line-height:1.3;font-weight:700}
p{margin:0;max-width:46ch;font-size:13px;color:var(--ink-2)}
.actions{display:flex;flex-wrap:wrap;justify-content:center;gap:8px;margin-top:8px}
.btn{display:inline-flex;align-items:center;height:34px;padding:0 16px;border-radius:999px;font-size:13px;font-weight:500;text-decoration:none;color:var(--key-ink);background:var(--key);box-shadow:0 0 0 1px var(--hair)}
.btn:hover{color:var(--ink)}
.btn.primary{background:var(--yes);color:var(--yes-ink);box-shadow:none}
pre{align-self:stretch;max-height:140px;margin:8px 0 0;overflow:auto;text-align:left;background:var(--well);border-radius:12px;padding:10px 12px;font:12px/1.45 ui-monospace,Menlo,Consolas,monospace;color:var(--ink-2);white-space:pre-wrap;word-break:break-word}
.meta{font-size:12px;color:var(--ink-3)}`;

/** The window's page: the crash card (components/crash.tsx) centred on Atlas's paper, sealed by
 * its policy (no script, nothing loaded from anywhere) and by the window (no preload, no script). */
function recoveryPage({
  failure,
  offer,
  version,
  note,
  copied,
}: {
  failure: Failure;
  offer: Offer;
  version: string;
  note: string | null;
  copied: boolean;
}): string {
  const { words, key: offerKey } = offered(offer);
  const copy = key({ action: "copy", label: copied ? "Copied" : "Copy details", primary: false });
  const quit = key({ action: "quit", label: "Quit Atlas", primary: false });
  return `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Atlas couldn&#39;t start</title><style>${STYLE}</style></head><body><main>
<h1>Atlas couldn&#39;t start</h1>
<p>${escapeHtml(failure.reason)}</p>
<p>${escapeHtml(words)}</p>
${note ? `<p role="alert">${escapeHtml(note)}</p>` : ""}
<div class="actions">${offerKey}${copy}${quit}</div>
<pre>${escapeHtml(failure.detail)}</pre>
<p class="meta">Atlas ${escapeHtml(version)}. Your data is safe.</p>
</main></body></html>`;
}
