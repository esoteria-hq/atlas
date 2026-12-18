// Custom `atlas://` protocol handler: allowlisted navigation targets, cold-launch queuing, and
// OS protocol registration guarded against dev, verify, and custom ATLAS_HOME runs.
import type { MainWindowPage } from "../preload/bridge";

export const ATLAS_SCHEME = "atlas";

const ATLAS_PREFIX = new RegExp(`^${ATLAS_SCHEME}:\\/\\/`, "i");

const ALLOWED_TARGETS: ReadonlyMap<string, MainWindowPage> = new Map([
  ["", "home"],
  ["home", "home"],
  ["connectors", "connectors"],
]);

type PendingTarget = MainWindowPage | "show";

interface DeepLinkHandler {
  handleUrl(raw: string): boolean;
  handleArgv(argv: readonly string[]): boolean;
  ready(): void;
}

export function parseDeepLink(raw: string): MainWindowPage | null {
  if (!ATLAS_PREFIX.test(raw)) return null;
  if (raw.includes("?") || raw.includes("#")) return null;
  const parsed = URL.parse(raw);
  if (!parsed || parsed.protocol !== `${ATLAS_SCHEME}:`) return null;
  if (parsed.username || parsed.password || parsed.port) return null;
  if (parsed.search || parsed.hash) return null;
  if (parsed.pathname !== "" && parsed.pathname !== "/") return null;
  return ALLOWED_TARGETS.get(parsed.hostname.toLowerCase()) ?? null;
}

export function deepLinkFromArgv(argv: readonly string[]): string | null {
  for (const arg of argv) {
    if (ATLAS_PREFIX.test(arg)) return arg;
  }
  return null;
}

export function createDeepLinkHandler({
  open,
  show,
}: {
  open: (page: MainWindowPage) => void;
  show: () => void;
}): DeepLinkHandler {
  let pending: PendingTarget | null = null;
  let isReady = false;

  const dispatch = (target: PendingTarget): void => {
    if (target === "show") show();
    else open(target);
  };

  const handleUrl = (raw: string): boolean => {
    if (!ATLAS_PREFIX.test(raw)) return false;
    const target: PendingTarget = parseDeepLink(raw) ?? "show";
    if (isReady) dispatch(target);
    else pending = target;
    return true;
  };

  const handleArgv = (argv: readonly string[]): boolean => {
    const url = deepLinkFromArgv(argv);
    return url !== null ? handleUrl(url) : false;
  };

  const ready = (): void => {
    isReady = true;
    if (pending === null) return;
    const target = pending;
    pending = null;
    dispatch(target);
  };

  return { handleUrl, handleArgv, ready };
}

export function registerProtocolClient(
  app: Pick<Electron.App, "setAsDefaultProtocolClient" | "isPackaged">,
  options: { verifyRun: boolean; customHome: boolean },
): boolean {
  if (!app.isPackaged || options.verifyRun || options.customHome) return false;
  return app.setAsDefaultProtocolClient(ATLAS_SCHEME);
}

/** Wires `open-url`, cold-launch `argv`, OS protocol registration, and `second-instance` once
 * ready; returns the `ready()` callback to invoke after the main window exists. */
export function installDeepLinks(
  app: Pick<Electron.App, "on" | "setAsDefaultProtocolClient" | "isPackaged">,
  open: (page: MainWindowPage) => void,
  show: () => void,
  verifyRun: boolean,
): () => void {
  const deepLinks = createDeepLinkHandler({ open, show });
  app.on("open-url", (event, url) => {
    event.preventDefault();
    deepLinks.handleUrl(url);
  });
  deepLinks.handleArgv(process.argv);
  registerProtocolClient(app, { verifyRun, customHome: Boolean(process.env["ATLAS_HOME"]) });
  return () => {
    app.on("activate", show);
    app.on("second-instance", (_event, argv) => {
      if (!deepLinks.handleArgv(argv)) show();
    });
    deepLinks.ready();
  };
}
