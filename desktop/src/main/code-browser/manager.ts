// Isolated WebContentsView manager for Atlas Code's embedded Chromium browser preview.
import { randomUUID } from "node:crypto";
import type {
  CodeBrowserActionResult,
  CodeBrowserAttachParams,
  CodeBrowserAttachResult,
  CodeBrowserBounds,
  CodeBrowserEvent,
  CodeBrowserScreenshotResult,
} from "../../preload/edges/code-browser";
import { isRecord } from "../../shared/narrow";
import { isAllowedFrameUrl, sanitizeBounds, validatePreviewUrl } from "./url";

/** Isolated Electron partition so preview cookies/auth stay separate from Atlas's own session. */
export const CODE_BROWSER_PARTITION = "persist:code-browser";

const MAX_ACTIVE_VIEWS = 12;
const MAX_ERROR_MESSAGE_LENGTH = 1_500;
const ERR_ABORTED = -3;

export interface CodeBrowserWebPreferences {
  readonly partition: string;
  readonly sandbox: true;
  readonly contextIsolation: true;
  readonly nodeIntegration: false;
  readonly webSecurity: true;
  readonly devTools: true;
}

interface CodeBrowserCapturedImage {
  isEmpty(): boolean;
  toPNG(): Buffer;
  getSize(): { width: number; height: number };
}

export interface CodeBrowserSessionPort {
  readonly webRequest: {
    onCompleted(
      listener:
        | ((details: {
            webContentsId?: number;
            method: string;
            url: string;
            statusCode: number;
            statusLine?: string;
          }) => void)
        | null,
    ): void;
    onErrorOccurred(
      listener:
        | ((details: {
            webContentsId?: number;
            method: string;
            url: string;
            error: string;
          }) => void)
        | null,
    ): void;
  };
  setPermissionRequestHandler(
    handler:
      | ((contents: unknown, permission: string, callback: (granted: boolean) => void) => void)
      | null,
  ): void;
  setPermissionCheckHandler(handler: (() => boolean) | null): void;
}

export interface CodeBrowserWebContentsPort {
  readonly id: number;
  readonly session: CodeBrowserSessionPort;
  isDestroyed(): boolean;
  getURL(): string;
  getTitle(): string;
  loadURL(url: string): Promise<void>;
  reload(): void;
  isDevToolsOpened(): boolean;
  openDevTools(options?: { mode: "right" | "bottom" | "undocked" | "detach" }): void;
  closeDevTools(): void;
  capturePage(): Promise<CodeBrowserCapturedImage>;
  setWindowOpenHandler(handler: (details: { url: string }) => { action: "allow" | "deny" }): void;
  on(event: string, listener: (...args: unknown[]) => void): unknown;
  removeAllListeners(event?: string): unknown;
  close(): void;
}

export interface CodeBrowserViewPort {
  readonly webContents: CodeBrowserWebContentsPort;
  setBounds(bounds: CodeBrowserBounds): void;
  setVisible(visible: boolean): void;
}

export interface CodeBrowserHostWindow {
  isDestroyed(): boolean;
  readonly contentView: {
    addChildView(view: CodeBrowserViewPort): void;
    removeChildView(view: CodeBrowserViewPort): void;
  };
}

interface CodeBrowserManagerOptions {
  hostWindowFor(ownerId: number): CodeBrowserHostWindow | null;
  createView(webPreferences: CodeBrowserWebPreferences): CodeBrowserViewPort;
  onEvent(ownerId: number, event: CodeBrowserEvent): void;
  now?: () => number;
  maxViews?: number;
}

interface ManagedView {
  readonly viewId: string;
  readonly ownerId: number;
  readonly sessionId: string;
  readonly host: CodeBrowserHostWindow;
  readonly view: CodeBrowserViewPort;
  destroyed: boolean;
}

/** Owns live sandboxed WebContentsViews keyed by viewId and isolated per owning BrowserWindow. */
export class CodeBrowserManager {
  private readonly views = new Map<string, ManagedView>();
  private readonly viewsByWebContentsId = new Map<number, ManagedView>();
  private readonly instrumentedSessions = new WeakSet<CodeBrowserSessionPort>();
  private readonly hostWindowFor: CodeBrowserManagerOptions["hostWindowFor"];
  private readonly createView: CodeBrowserManagerOptions["createView"];
  private readonly onEvent: CodeBrowserManagerOptions["onEvent"];
  private readonly now: () => number;
  private readonly maxViews: number;

  constructor(options: CodeBrowserManagerOptions) {
    this.hostWindowFor = options.hostWindowFor;
    this.createView = options.createView;
    this.onEvent = options.onEvent;
    this.now = options.now ?? Date.now;
    this.maxViews = options.maxViews ?? MAX_ACTIVE_VIEWS;
  }

  activeCount(): number {
    return this.views.size;
  }

  async attach(ownerId: number, params: CodeBrowserAttachParams): Promise<CodeBrowserAttachResult> {
    if (this.views.size >= this.maxViews) {
      return {
        ok: false,
        error: `Too many active browser previews (${this.maxViews}). Close one before opening another.`,
      };
    }
    const host = this.hostWindowFor(ownerId);
    if (!host || host.isDestroyed()) {
      return { ok: false, error: "Atlas's window is unavailable for browser preview." };
    }
    const sessionId =
      typeof params?.sessionId === "string" && params.sessionId.trim()
        ? params.sessionId.trim()
        : "default";

    let initialUrl: string | null = null;
    if (params?.url !== undefined && params.url !== null && params.url !== "") {
      const checked = validatePreviewUrl(params.url);
      if (!checked.ok) return checked;
      initialUrl = checked.url;
    }

    const bounds = sanitizeBounds(params?.bounds);
    const view = this.createView({
      partition: CODE_BROWSER_PARTITION,
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
      webSecurity: true,
      devTools: true,
    });

    const viewId = randomUUID();
    const managed: ManagedView = {
      viewId,
      ownerId,
      sessionId,
      host,
      view,
      destroyed: false,
    };

    this.views.set(viewId, managed);
    this.viewsByWebContentsId.set(view.webContents.id, managed);

    this.instrumentSession(view.webContents.session);
    this.installGuardsAndListeners(managed);

    host.contentView.addChildView(view);
    if (bounds && bounds.width > 0 && bounds.height > 0 && initialUrl) {
      view.setBounds(bounds);
      view.setVisible(true);
    } else {
      view.setBounds(bounds ?? { x: 0, y: 0, width: 0, height: 0 });
      view.setVisible(false);
    }

    if (initialUrl) {
      // Kick off navigation without blocking attach() so the renderer receives viewId promptly
      // and stays responsive to resize, reload, and live console/network events during first load.
      void this.loadUrlSafely(view.webContents, initialUrl);
    }

    return { ok: true, viewId, url: initialUrl };
  }

  async navigate(
    ownerId: number,
    viewId: string,
    rawUrl: string,
  ): Promise<CodeBrowserActionResult> {
    const managed = this.ownedView(ownerId, viewId);
    if (!managed) return { ok: false, error: "Browser preview is no longer open." };
    const checked = validatePreviewUrl(rawUrl);
    if (!checked.ok) return checked;
    const loaded = await this.loadUrlSafely(managed.view.webContents, checked.url);
    return loaded;
  }

  reload(ownerId: number, viewId: string): void {
    const managed = this.ownedView(ownerId, viewId);
    if (!managed) return;
    managed.view.webContents.reload();
  }

  setBounds(ownerId: number, viewId: string, rawBounds: CodeBrowserBounds): void {
    const managed = this.ownedView(ownerId, viewId);
    if (!managed) return;
    const bounds = sanitizeBounds(rawBounds);
    if (!bounds) return;
    managed.view.setBounds(bounds);
    managed.view.setVisible(bounds.width > 0 && bounds.height > 0);
  }

  hide(ownerId: number, viewId: string): void {
    const managed = this.ownedView(ownerId, viewId);
    if (!managed) return;
    managed.view.setVisible(false);
  }

  async openDevTools(ownerId: number, viewId: string): Promise<CodeBrowserActionResult> {
    const managed = this.ownedView(ownerId, viewId);
    if (!managed) return { ok: false, error: "Browser preview is no longer open." };
    const wc = managed.view.webContents;
    if (wc.isDevToolsOpened()) {
      wc.closeDevTools();
    } else {
      wc.openDevTools({ mode: "detach" });
    }
    return { ok: true };
  }

  async captureScreenshot(ownerId: number, viewId: string): Promise<CodeBrowserScreenshotResult> {
    const managed = this.ownedView(ownerId, viewId);
    if (!managed) return { ok: false, error: "Browser preview is no longer open." };
    try {
      const image = await managed.view.webContents.capturePage();
      if (image.isEmpty()) {
        return { ok: false, error: "Preview screenshot was empty." };
      }
      const png = image.toPNG();
      const size = image.getSize();
      const url = managed.view.webContents.getURL() || null;
      return {
        ok: true,
        dataBase64: png.toString("base64"),
        mimeType: "image/png",
        width: size.width,
        height: size.height,
        url,
      };
    } catch (error) {
      return {
        ok: false,
        error:
          error instanceof Error && error.message
            ? error.message
            : "Atlas couldn't capture the browser preview.",
      };
    }
  }

  async destroy(ownerId: number, viewId: string): Promise<void> {
    const managed = this.ownedView(ownerId, viewId);
    if (!managed) return;
    this.teardownView(managed);
  }

  async destroyOwner(ownerId: number): Promise<void> {
    const owned = [...this.views.values()].filter((view) => view.ownerId === ownerId);
    for (const managed of owned) {
      this.teardownView(managed);
    }
  }

  destroyAllNow(): void {
    const active = [...this.views.values()];
    for (const managed of active) {
      this.teardownView(managed);
    }
  }

  private ownedView(ownerId: number, viewId: string): ManagedView | null {
    if (typeof viewId !== "string" || !viewId) return null;
    const managed = this.views.get(viewId);
    if (!managed || managed.ownerId !== ownerId || managed.destroyed) return null;
    if (managed.view.webContents.isDestroyed()) {
      this.teardownView(managed);
      return null;
    }
    return managed;
  }

  private instrumentSession(sess: CodeBrowserSessionPort): void {
    if (this.instrumentedSessions.has(sess)) return;
    this.instrumentedSessions.add(sess);

    // Deny privileged browser permissions (mic, camera, geolocation, clipboard-read) on previews.
    sess.setPermissionRequestHandler((_contents, _permission, callback) => {
      callback(false);
    });
    sess.setPermissionCheckHandler(() => false);

    sess.webRequest.onCompleted((details) => {
      if (typeof details.webContentsId !== "number" || details.statusCode < 400) return;
      const managed = this.viewsByWebContentsId.get(details.webContentsId);
      if (!managed || managed.destroyed) return;
      this.onEvent(managed.ownerId, {
        kind: "network-error",
        viewId: managed.viewId,
        method: details.method,
        url: details.url,
        statusCode: details.statusCode,
        errorText: details.statusLine?.trim() || `HTTP ${details.statusCode}`,
        timestamp: this.now(),
      });
    });

    sess.webRequest.onErrorOccurred((details) => {
      if (typeof details.webContentsId !== "number") return;
      if (details.error === "net::ERR_ABORTED") return;
      const managed = this.viewsByWebContentsId.get(details.webContentsId);
      if (!managed || managed.destroyed) return;
      this.onEvent(managed.ownerId, {
        kind: "network-error",
        viewId: managed.viewId,
        method: details.method,
        url: details.url,
        statusCode: null,
        errorText: truncate(details.error || "Network request failed"),
        timestamp: this.now(),
      });
    });
  }

  private installGuardsAndListeners(managed: ManagedView): void {
    const wc = managed.view.webContents;

    // Preview views carry no preload and never receive window.atlas; replace guardEveryWindow's
    // blanket navigation blocker with a strict http(s)-only navigation policy so local apps work.
    wc.removeAllListeners("will-navigate");
    wc.removeAllListeners("will-frame-navigate");

    wc.on("will-navigate", (event, url) => {
      if (typeof url !== "string" || !validatePreviewUrl(url).ok) {
        prevent(event);
      }
    });

    wc.on("will-frame-navigate", (details) => {
      const url = isRecord(details) && typeof details["url"] === "string" ? details["url"] : "";
      if (!isAllowedFrameUrl(url)) {
        prevent(details);
      }
    });

    wc.setWindowOpenHandler(({ url }) => {
      const checked = validatePreviewUrl(url);
      if (checked.ok && !managed.destroyed && !wc.isDestroyed()) {
        void this.loadUrlSafely(wc, checked.url);
      }
      return { action: "deny" };
    });

    wc.on("console-message", (...args) => {
      if (managed.destroyed) return;
      const parsed = parseConsoleError(args);
      if (!parsed) return;
      this.onEvent(managed.ownerId, {
        kind: "console-error",
        viewId: managed.viewId,
        level: parsed.level,
        message: truncate(parsed.message),
        source: parsed.source,
        line: parsed.line,
        timestamp: this.now(),
      });
    });

    wc.on("did-fail-load", (_event, errorCode, errorDescription, validatedUrl, isMainFrame) => {
      if (managed.destroyed) return;
      if (errorCode === ERR_ABORTED) return;
      if (isMainFrame === false) return;
      this.onEvent(managed.ownerId, {
        kind: "load-error",
        viewId: managed.viewId,
        url: typeof validatedUrl === "string" ? validatedUrl : "",
        errorCode: typeof errorCode === "number" ? errorCode : -1,
        errorDescription: truncate(
          typeof errorDescription === "string" && errorDescription
            ? errorDescription
            : "Page failed to load",
        ),
        timestamp: this.now(),
      });
    });

    wc.on("render-process-gone", (_event, details) => {
      if (managed.destroyed) return;
      const reason =
        isRecord(details) && typeof details["reason"] === "string" ? details["reason"] : "crashed";
      this.onEvent(managed.ownerId, {
        kind: "crashed",
        viewId: managed.viewId,
        reason,
        timestamp: this.now(),
      });
    });

    const emitNavigated = (url: unknown) => {
      if (managed.destroyed || typeof url !== "string" || !validatePreviewUrl(url).ok) return;
      this.onEvent(managed.ownerId, {
        kind: "navigated",
        viewId: managed.viewId,
        url,
        title: wc.isDestroyed() ? "" : wc.getTitle(),
      });
    };

    wc.on("did-navigate", (_event, url) => emitNavigated(url));
    wc.on("did-navigate-in-page", (_event, url, isMainFrame) => {
      if (isMainFrame !== false) emitNavigated(url);
    });

    wc.on("did-start-loading", () => {
      if (managed.destroyed) return;
      this.onEvent(managed.ownerId, { kind: "loading", viewId: managed.viewId, loading: true });
    });

    wc.on("did-stop-loading", () => {
      if (managed.destroyed) return;
      this.onEvent(managed.ownerId, { kind: "loading", viewId: managed.viewId, loading: false });
    });

    wc.on("devtools-opened", () => {
      if (managed.destroyed) return;
      this.onEvent(managed.ownerId, { kind: "devtools", viewId: managed.viewId, open: true });
    });

    wc.on("devtools-closed", () => {
      if (managed.destroyed) return;
      this.onEvent(managed.ownerId, { kind: "devtools", viewId: managed.viewId, open: false });
    });
  }

  private async loadUrlSafely(
    wc: CodeBrowserWebContentsPort,
    url: string,
  ): Promise<CodeBrowserActionResult> {
    try {
      await wc.loadURL(url);
      return { ok: true };
    } catch (error) {
      if (isAbortedLoad(error)) return { ok: true };
      return {
        ok: false,
        error: error instanceof Error && error.message ? error.message : `Couldn't open ${url}.`,
      };
    }
  }

  private teardownView(managed: ManagedView): void {
    if (managed.destroyed) return;
    managed.destroyed = true;
    this.views.delete(managed.viewId);
    this.viewsByWebContentsId.delete(managed.view.webContents.id);
    try {
      managed.view.setVisible(false);
    } catch {
      // View may already be disposed.
    }
    try {
      if (!managed.host.isDestroyed()) {
        managed.host.contentView.removeChildView(managed.view);
      }
    } catch {
      // Host window may already be closing.
    }
    try {
      const wc = managed.view.webContents;
      if (!wc.isDestroyed()) {
        if (wc.isDevToolsOpened()) wc.closeDevTools();
        wc.close();
      }
    } catch {
      // WebContents may already be destroyed.
    }
  }
}

function prevent(target: unknown): void {
  if (!isRecord(target)) return;
  const fn = target["preventDefault"];
  if (typeof fn === "function") {
    Reflect.apply(fn, target, []);
  }
}

function parseConsoleError(
  args: readonly unknown[],
): { level: "error"; message: string; source: string; line: number } | null {
  const first = args[0];
  // Electron 35+ / 44 passes an Event carrying level, message, sourceId, lineNumber.
  if (isRecord(first) && typeof first["message"] === "string") {
    if (first["level"] !== "error") return null;
    return {
      level: "error",
      message: first["message"],
      source: typeof first["sourceId"] === "string" ? first["sourceId"] : "",
      line: typeof first["lineNumber"] === "number" ? first["lineNumber"] : 0,
    };
  }
  // Also accept Electron's positional (event, level, message, line, sourceId) arguments.
  const positionalLevel = args[1];
  const positionalMessage = args[2];
  if (positionalLevel === 3 && typeof positionalMessage === "string") {
    return {
      level: "error",
      message: positionalMessage,
      source: typeof args[4] === "string" ? args[4] : "",
      line: typeof args[3] === "number" ? args[3] : 0,
    };
  }
  return null;
}

function isAbortedLoad(error: unknown): boolean {
  if (!isRecord(error)) return false;
  return error["errno"] === ERR_ABORTED || error["code"] === "ERR_ABORTED";
}

function truncate(text: string): string {
  return text.length > MAX_ERROR_MESSAGE_LENGTH
    ? `${text.slice(0, MAX_ERROR_MESSAGE_LENGTH - 3)}...`
    : text;
}
