// Unit tests for Atlas Code's main-process WebContentsView browser preview manager and URL guard.
import { EventEmitter } from "node:events";
import { describe, expect, it, vi } from "vitest";
import {
  CODE_BROWSER_PARTITION,
  CodeBrowserManager,
  type CodeBrowserHostWindow,
  type CodeBrowserSessionPort,
  type CodeBrowserViewPort,
  type CodeBrowserWebContentsPort,
  type CodeBrowserWebPreferences,
} from "../../src/main/code-browser/manager";
import {
  isAllowedFrameUrl,
  sanitizeBounds,
  validatePreviewUrl,
} from "../../src/main/code-browser/url";
import type { CodeBrowserBounds, CodeBrowserEvent } from "../../src/preload/edges/code-browser";

interface FakeViewHarness {
  view: CodeBrowserViewPort;
  webContents: FakeWebContents;
  bounds: CodeBrowserBounds;
  visible: boolean;
  windowOpenHandler: ((details: { url: string }) => { action: "allow" | "deny" }) | null;
  loadedUrls: string[];
  reloadCount: number;
  devToolsOpenedWith: Array<{ mode?: string }>;
  devToolsClosed: number;
  closed: boolean;
  destroyed: boolean;
  capturePng: Buffer;
  captureSize: { width: number; height: number };
  currentUrl: string;
  currentTitle: string;
}

class FakeWebContents extends EventEmitter implements CodeBrowserWebContentsPort {
  readonly id: number;
  readonly session: CodeBrowserSessionPort;
  private destroyed = false;
  private devToolsOpen = false;

  constructor(
    id: number,
    session: CodeBrowserSessionPort,
    private readonly harness: () => FakeViewHarness,
  ) {
    super();
    this.id = id;
    this.session = session;
  }

  isDestroyed(): boolean {
    return this.destroyed;
  }

  getURL(): string {
    return this.harness().currentUrl;
  }

  getTitle(): string {
    return this.harness().currentTitle;
  }

  async loadURL(url: string): Promise<void> {
    this.harness().loadedUrls.push(url);
    this.harness().currentUrl = url;
  }

  reload(): void {
    this.harness().reloadCount += 1;
  }

  isDevToolsOpened(): boolean {
    return this.devToolsOpen;
  }

  openDevTools(options?: { mode: "right" | "bottom" | "undocked" | "detach" }): void {
    this.devToolsOpen = true;
    this.harness().devToolsOpenedWith.push(options ?? {});
    this.emit("devtools-opened");
  }

  closeDevTools(): void {
    this.devToolsOpen = false;
    this.harness().devToolsClosed += 1;
    this.emit("devtools-closed");
  }

  async capturePage(): Promise<{
    isEmpty(): boolean;
    toPNG(): Buffer;
    getSize(): { width: number; height: number };
  }> {
    const h = this.harness();
    return {
      isEmpty: () => h.capturePng.length === 0,
      toPNG: () => h.capturePng,
      getSize: () => h.captureSize,
    };
  }

  setWindowOpenHandler(handler: (details: { url: string }) => { action: "allow" | "deny" }): void {
    this.harness().windowOpenHandler = handler;
  }

  close(): void {
    this.harness().closed = true;
    this.destroyed = true;
    this.harness().destroyed = true;
  }
}

class FakeSession implements CodeBrowserSessionPort {
  onCompletedListener:
    | ((details: {
        webContentsId?: number;
        method: string;
        url: string;
        statusCode: number;
        statusLine?: string;
      }) => void)
    | null = null;
  onErrorOccurredListener:
    | ((details: { webContentsId?: number; method: string; url: string; error: string }) => void)
    | null = null;
  permissionRequestHandler:
    ((contents: unknown, permission: string, callback: (granted: boolean) => void) => void) | null =
    null;
  permissionCheckHandler: (() => boolean) | null = null;

  readonly webRequest = {
    onCompleted: (
      listener:
        | ((details: {
            webContentsId?: number;
            method: string;
            url: string;
            statusCode: number;
            statusLine?: string;
          }) => void)
        | null,
    ) => {
      this.onCompletedListener = listener;
    },
    onErrorOccurred: (
      listener:
        | ((details: {
            webContentsId?: number;
            method: string;
            url: string;
            error: string;
          }) => void)
        | null,
    ) => {
      this.onErrorOccurredListener = listener;
    },
  };

  setPermissionRequestHandler(
    handler:
      | ((contents: unknown, permission: string, callback: (granted: boolean) => void) => void)
      | null,
  ): void {
    this.permissionRequestHandler = handler;
  }

  setPermissionCheckHandler(handler: (() => boolean) | null): void {
    this.permissionCheckHandler = handler;
  }
}

function makeHostWindow(): CodeBrowserHostWindow & {
  children: CodeBrowserViewPort[];
  destroyed: boolean;
} {
  const children: CodeBrowserViewPort[] = [];
  const host = {
    children,
    destroyed: false,
    isDestroyed: () => host.destroyed,
    contentView: {
      addChildView: (view: CodeBrowserViewPort) => {
        if (!children.includes(view)) children.push(view);
      },
      removeChildView: (view: CodeBrowserViewPort) => {
        const idx = children.indexOf(view);
        if (idx >= 0) children.splice(idx, 1);
      },
    },
  };
  return host;
}

function makeManagerHarness(options: { maxViews?: number } = {}) {
  const session = new FakeSession();
  const hosts = new Map<number, ReturnType<typeof makeHostWindow>>();
  const createdViews: FakeViewHarness[] = [];
  const createOptions: CodeBrowserWebPreferences[] = [];
  const events: { ownerId: number; event: CodeBrowserEvent }[] = [];
  let nextWcId = 100;

  const ensureHost = (ownerId: number) => {
    let host = hosts.get(ownerId);
    if (!host) {
      host = makeHostWindow();
      hosts.set(ownerId, host);
    }
    return host;
  };

  const manager = new CodeBrowserManager({
    ...(options.maxViews !== undefined ? { maxViews: options.maxViews } : {}),
    now: () => 1_700_000_000_000,
    hostWindowFor: (ownerId) => ensureHost(ownerId),
    createView: (webPreferences) => {
      createOptions.push(webPreferences);
      const wcId = ++nextWcId;
      const box: { current?: FakeViewHarness } = {};
      const getHarness = (): FakeViewHarness => {
        if (!box.current) throw new Error("FakeViewHarness not initialized");
        return box.current;
      };
      const webContents = new FakeWebContents(wcId, session, getHarness);
      // Simulate guardEveryWindow registering blocking listeners on web-contents-created.
      webContents.on("will-navigate", (e: { preventDefault(): void }) => {
        e.preventDefault();
      });
      webContents.on("will-frame-navigate", (d: { preventDefault(): void }) => {
        d.preventDefault();
      });
      const view: CodeBrowserViewPort = {
        webContents,
        setBounds: (bounds) => {
          getHarness().bounds = bounds;
        },
        setVisible: (visible) => {
          getHarness().visible = visible;
        },
      };
      const harness: FakeViewHarness = {
        view,
        webContents,
        bounds: { x: 0, y: 0, width: 0, height: 0 },
        visible: false,
        windowOpenHandler: null,
        loadedUrls: [],
        reloadCount: 0,
        devToolsOpenedWith: [],
        devToolsClosed: 0,
        closed: false,
        destroyed: false,
        capturePng: Buffer.from("fake-png-bytes"),
        captureSize: { width: 800, height: 600 },
        currentUrl: "",
        currentTitle: "App",
      };
      box.current = harness;
      createdViews.push(harness);
      return view;
    },
    onEvent: (ownerId, event) => {
      events.push({ ownerId, event });
    },
  });

  return { manager, session, hosts, ensureHost, createdViews, createOptions, events };
}

describe("code-browser URL and bounds validation", () => {
  it("allows http and https URLs and rejects file, javascript, data, chrome, and atlas-page schemes", () => {
    expect(validatePreviewUrl("http://localhost:3000/dashboard?x=1")).toEqual({
      ok: true,
      url: "http://localhost:3000/dashboard?x=1",
    });
    expect(validatePreviewUrl("https://127.0.0.1:5173/")).toEqual({
      ok: true,
      url: "https://127.0.0.1:5173/",
    });
    for (const bad of [
      "",
      "   ",
      "file:///etc/passwd",
      "javascript:alert(1)",
      "data:text/html,<script>alert(1)</script>",
      "chrome://settings",
      "devtools://devtools/bundled/inspector.html",
      "atlas-page://view-1/",
      "ftp://example.com/file",
      "http://localhost:3000/\u0000bad",
      null,
      42,
    ]) {
      expect(validatePreviewUrl(bad).ok, String(bad)).toBe(false);
    }
  });

  it("allows http, https, and about:blank subframes and blocks dangerous schemes", () => {
    expect(isAllowedFrameUrl("http://localhost:3000/frame")).toBe(true);
    expect(isAllowedFrameUrl("https://example.com/embed")).toBe(true);
    expect(isAllowedFrameUrl("about:blank")).toBe(true);
    expect(isAllowedFrameUrl("file:///etc/passwd")).toBe(false);
    expect(isAllowedFrameUrl("javascript:alert(1)")).toBe(false);
    expect(isAllowedFrameUrl("atlas-page://sealed/")).toBe(false);
  });

  it("sanitizes bounds to clamped non-negative integer sizes", () => {
    expect(sanitizeBounds({ x: 10.4, y: 20.6, width: 500.2, height: 400.9 })).toEqual({
      x: 10,
      y: 21,
      width: 500,
      height: 401,
    });
    expect(sanitizeBounds({ x: -5, y: 0, width: -10, height: 0 })).toEqual({
      x: -5,
      y: 0,
      width: 0,
      height: 0,
    });
    expect(sanitizeBounds({ x: Number.NaN, y: 0, width: 100, height: 100 })).toBeNull();
    expect(sanitizeBounds(null)).toBeNull();
  });
});

describe("CodeBrowserManager", () => {
  it("creates an isolated sandboxed WebContentsView without preload, enforces http(s) guards, and denies permissions", async () => {
    const { manager, session, hosts, createdViews, createOptions } = makeManagerHarness();

    const attached = await manager.attach(1, {
      sessionId: "sess-1",
      url: "http://localhost:5173",
      bounds: { x: 400, y: 80, width: 600, height: 500 },
    });
    expect(attached.ok).toBe(true);
    if (!attached.ok) return;

    expect(createOptions).toHaveLength(1);
    expect(createOptions[0]).toMatchObject({
      partition: CODE_BROWSER_PARTITION,
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
      webSecurity: true,
      devTools: true,
    });
    expect(createOptions[0]).not.toHaveProperty("preload");

    const view = createdViews[0];
    expect(view).toBeDefined();
    if (!view) return;
    expect(hosts.get(1)?.children).toEqual([view.view]);
    expect(view.bounds).toEqual({ x: 400, y: 80, width: 600, height: 500 });
    expect(view.visible).toBe(true);
    expect(view.loadedUrls).toEqual(["http://localhost:5173/"]);

    // In-page http(s) navigation is allowed (guardEveryWindow's blanket blocker was replaced).
    const allowNav = { preventDefault: vi.fn() };
    view.webContents.emit("will-navigate", allowNav, "http://localhost:5173/settings");
    expect(allowNav.preventDefault).not.toHaveBeenCalled();

    // Non-http(s) navigation is strictly blocked.
    const blockNav = { preventDefault: vi.fn() };
    view.webContents.emit("will-navigate", blockNav, "file:///etc/passwd");
    expect(blockNav.preventDefault).toHaveBeenCalledTimes(1);

    const blockJs = { preventDefault: vi.fn() };
    view.webContents.emit("will-navigate", blockJs, "javascript:alert(1)");
    expect(blockJs.preventDefault).toHaveBeenCalledTimes(1);

    // Subframe navigation allows http(s) and about:blank, blocks file:.
    const allowFrame = { url: "https://example.com/embed", preventDefault: vi.fn() };
    view.webContents.emit("will-frame-navigate", allowFrame);
    expect(allowFrame.preventDefault).not.toHaveBeenCalled();

    const blockFrame = { url: "file:///etc/hosts", preventDefault: vi.fn() };
    view.webContents.emit("will-frame-navigate", blockFrame);
    expect(blockFrame.preventDefault).toHaveBeenCalledTimes(1);

    // Window open handler always denies popups, redirecting safe http(s) URLs in-place.
    expect(view.windowOpenHandler?.({ url: "http://localhost:5173/auth" })).toEqual({
      action: "deny",
    });
    expect(view.loadedUrls).toContain("http://localhost:5173/auth");

    const beforeCount = view.loadedUrls.length;
    expect(view.windowOpenHandler?.({ url: "file:///etc/passwd" })).toEqual({ action: "deny" });
    expect(view.loadedUrls).toHaveLength(beforeCount);

    // Permissions on the preview partition are denied by default.
    let granted: boolean | null = null;
    session.permissionRequestHandler?.(view.webContents, "media", (yes) => {
      granted = yes;
    });
    expect(granted).toBe(false);
    expect(session.permissionCheckHandler?.()).toBe(false);
  });

  it("captures console errors, HTTP >=400 and network errors, load failures, crashes, and navigation events", async () => {
    const { manager, session, createdViews, events } = makeManagerHarness();
    const attached = await manager.attach(7, { sessionId: "sess-err" });
    expect(attached.ok).toBe(true);
    if (!attached.ok) return;

    const view = createdViews[0];
    expect(view).toBeDefined();
    if (!view) return;
    view.currentTitle = "Demo App";

    // Console error (Electron 44 event object signature).
    view.webContents.emit("console-message", {
      level: "error",
      message: "Uncaught TypeError: boom",
      sourceId: "http://localhost:3000/src/App.tsx",
      lineNumber: 42,
    });
    // Non-error info logs are ignored.
    view.webContents.emit("console-message", {
      level: "info",
      message: "HMR connected",
      sourceId: "http://localhost:3000/vite",
      lineNumber: 1,
    });

    // HTTP 500 error routed to this webContentsId; HTTP 200 and other webContentsId ignored.
    session.onCompletedListener?.({
      webContentsId: view.webContents.id,
      method: "POST",
      url: "http://localhost:3000/api/items",
      statusCode: 500,
      statusLine: "HTTP/1.1 500 Internal Server Error",
    });
    session.onCompletedListener?.({
      webContentsId: view.webContents.id,
      method: "GET",
      url: "http://localhost:3000/ok",
      statusCode: 200,
    });
    session.onCompletedListener?.({
      webContentsId: 9999,
      method: "GET",
      url: "http://localhost:3000/other-view",
      statusCode: 404,
    });

    // Network failure (ERR_CONNECTION_REFUSED captured, ERR_ABORTED ignored).
    session.onErrorOccurredListener?.({
      webContentsId: view.webContents.id,
      method: "GET",
      url: "http://localhost:3000/api/down",
      error: "net::ERR_CONNECTION_REFUSED",
    });
    session.onErrorOccurredListener?.({
      webContentsId: view.webContents.id,
      method: "GET",
      url: "http://localhost:3000/cancelled",
      error: "net::ERR_ABORTED",
    });

    // Load failure (-3 ERR_ABORTED ignored, -102 captured).
    view.webContents.emit("did-fail-load", {}, -3, "ERR_ABORTED", "http://localhost:3000/", true);
    view.webContents.emit(
      "did-fail-load",
      {},
      -102,
      "ERR_CONNECTION_REFUSED",
      "http://localhost:3000/",
      true,
    );

    // Crash and navigation events.
    view.webContents.emit("render-process-gone", {}, { reason: "crashed" });
    view.webContents.emit("did-navigate", {}, "http://localhost:3000/home");

    const viewEvents = events.filter((e) => e.ownerId === 7).map((e) => e.event);
    expect(viewEvents).toEqual([
      {
        kind: "console-error",
        viewId: attached.viewId,
        level: "error",
        message: "Uncaught TypeError: boom",
        source: "http://localhost:3000/src/App.tsx",
        line: 42,
        timestamp: 1_700_000_000_000,
      },
      {
        kind: "network-error",
        viewId: attached.viewId,
        method: "POST",
        url: "http://localhost:3000/api/items",
        statusCode: 500,
        errorText: "HTTP/1.1 500 Internal Server Error",
        timestamp: 1_700_000_000_000,
      },
      {
        kind: "network-error",
        viewId: attached.viewId,
        method: "GET",
        url: "http://localhost:3000/api/down",
        statusCode: null,
        errorText: "net::ERR_CONNECTION_REFUSED",
        timestamp: 1_700_000_000_000,
      },
      {
        kind: "load-error",
        viewId: attached.viewId,
        url: "http://localhost:3000/",
        errorCode: -102,
        errorDescription: "ERR_CONNECTION_REFUSED",
        timestamp: 1_700_000_000_000,
      },
      {
        kind: "crashed",
        viewId: attached.viewId,
        reason: "crashed",
        timestamp: 1_700_000_000_000,
      },
      {
        kind: "navigated",
        viewId: attached.viewId,
        url: "http://localhost:3000/home",
        title: "Demo App",
      },
    ]);
  });

  it("supports detached DevTools, PNG screenshot capture, bounds hiding, owner isolation, and clean teardown", async () => {
    const { manager, hosts, createdViews } = makeManagerHarness();
    const attached = await manager.attach(1, {
      sessionId: "sess-ops",
      url: "http://localhost:3000",
    });
    expect(attached.ok).toBe(true);
    if (!attached.ok) return;

    const view = createdViews[0];
    expect(view).toBeDefined();
    if (!view) return;
    // Another owner cannot navigate, reload, open DevTools, screenshot, or destroy this view.
    expect((await manager.navigate(99, attached.viewId, "http://localhost:4000")).ok).toBe(false);
    manager.reload(99, attached.viewId);
    expect(view.reloadCount).toBe(0);
    expect((await manager.openDevTools(99, attached.viewId)).ok).toBe(false);
    expect((await manager.captureScreenshot(99, attached.viewId)).ok).toBe(false);
    await manager.destroy(99, attached.viewId);
    expect(manager.activeCount()).toBe(1);

    // Non-http(s) navigate is rejected.
    expect((await manager.navigate(1, attached.viewId, "file:///etc/passwd")).ok).toBe(false);

    // Zero-size bounds hide the view; positive bounds show it.
    manager.setBounds(1, attached.viewId, { x: 0, y: 0, width: 0, height: 0 });
    expect(view.visible).toBe(false);
    manager.setBounds(1, attached.viewId, { x: 50, y: 60, width: 420, height: 320 });
    expect(view.visible).toBe(true);
    expect(view.bounds).toEqual({ x: 50, y: 60, width: 420, height: 320 });
    manager.hide(1, attached.viewId);
    expect(view.visible).toBe(false);

    // Reload works.
    manager.reload(1, attached.viewId);
    expect(view.reloadCount).toBe(1);

    // DevTools opens detached, and toggles closed when called again.
    expect(await manager.openDevTools(1, attached.viewId)).toEqual({ ok: true });
    expect(view.devToolsOpenedWith).toEqual([{ mode: "detach" }]);
    expect(await manager.openDevTools(1, attached.viewId)).toEqual({ ok: true });
    expect(view.devToolsClosed).toBe(1);

    // Screenshot captures PNG base64.
    const shot = await manager.captureScreenshot(1, attached.viewId);
    expect(shot).toEqual({
      ok: true,
      dataBase64: Buffer.from("fake-png-bytes").toString("base64"),
      mimeType: "image/png",
      width: 800,
      height: 600,
      url: "http://localhost:3000/",
    });

    // Destroy removes child view from host window and closes webContents.
    await manager.destroy(1, attached.viewId);
    expect(hosts.get(1)?.children).toEqual([]);
    expect(view.closed).toBe(true);
    expect(manager.activeCount()).toBe(0);
  });

  it("enforces maxViews cap and tears down all views on destroyOwner and destroyAllNow", async () => {
    const { manager, createdViews } = makeManagerHarness({ maxViews: 2 });
    const a = await manager.attach(1, { sessionId: "a" });
    const b = await manager.attach(2, { sessionId: "b" });
    const c = await manager.attach(1, { sessionId: "c" });
    expect(a.ok).toBe(true);
    expect(b.ok).toBe(true);
    expect(c.ok).toBe(false);

    await manager.destroyOwner(1);
    expect(createdViews[0]?.closed).toBe(true);
    expect(createdViews[1]?.closed).toBe(false);
    expect(manager.activeCount()).toBe(1);

    manager.destroyAllNow();
    expect(createdViews[1]?.closed).toBe(true);
    expect(manager.activeCount()).toBe(0);
  });
});
