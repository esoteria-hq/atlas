// Component tests for CodeBrowserTab: WebContentsView bridge, error tray, DevTools, screenshot,
// and iframe fallback.
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  CodeBrowserAttachParams,
  CodeBrowserBounds,
  CodeBrowserBridge,
  CodeBrowserEvent,
  CodeBrowserScreenshotResult,
} from "../../src/preload/edges/code-browser";
import {
  BoxHandlesContext,
  createBoxHandles,
  type BoxHandle,
} from "../../src/renderer/app/session/box-handle";
import { CodeBrowserTab, extractLocalhostUrl } from "../../src/renderer/app/session/CodeBrowserTab";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";

interface FakeBrowserHarness {
  bridge: CodeBrowserBridge;
  attached: CodeBrowserAttachParams[];
  navigated: { viewId: string; url: string }[];
  reloaded: string[];
  boundsUpdates: { viewId: string; bounds: CodeBrowserBounds }[];
  hidden: string[];
  destroyed: string[];
  devToolsOpened: string[];
  screenshots: string[];
  nextScreenshot: CodeBrowserScreenshotResult;
  emit: (event: CodeBrowserEvent) => void;
}

function makeFakeBrowser(): FakeBrowserHarness {
  let seq = 0;
  const listeners = new Set<(event: CodeBrowserEvent) => void>();
  const harness: FakeBrowserHarness = {
    attached: [],
    navigated: [],
    reloaded: [],
    boundsUpdates: [],
    hidden: [],
    destroyed: [],
    devToolsOpened: [],
    screenshots: [],
    nextScreenshot: {
      ok: true,
      dataBase64: btoa("fake-png-data"),
      mimeType: "image/png",
      width: 640,
      height: 480,
      url: "http://localhost:3000",
    },
    emit: (event) => {
      for (const listener of listeners) listener(event);
    },
    bridge: {
      attach: async (params) => {
        harness.attached.push(params);
        seq += 1;
        return { ok: true, viewId: `view-${seq}`, url: params.url ?? null };
      },
      navigate: async (viewId, url) => {
        harness.navigated.push({ viewId, url });
        return { ok: true };
      },
      reload: (viewId) => {
        harness.reloaded.push(viewId);
      },
      setBounds: (viewId, bounds) => {
        harness.boundsUpdates.push({ viewId, bounds });
      },
      hide: (viewId) => {
        harness.hidden.push(viewId);
      },
      destroy: async (viewId) => {
        harness.destroyed.push(viewId);
      },
      openDevTools: async (viewId) => {
        harness.devToolsOpened.push(viewId);
        return { ok: true };
      },
      captureScreenshot: async (viewId) => {
        harness.screenshots.push(viewId);
        return harness.nextScreenshot;
      },
      onEvent: (listener) => {
        listeners.add(listener);
        return () => listeners.delete(listener);
      },
    },
  };
  return harness;
}

function renderTab(options: {
  sessionId?: string;
  detectedUrl?: string | null;
  activeUrl?: string | null;
  browser?: FakeBrowserHarness | null;
  onNavigate?: (url: string) => void;
  stageMarkupResult?: boolean;
  putResult?: boolean;
}) {
  const base = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
  window.atlas = options.browser ? { ...base, codeBrowser: options.browser.bridge } : base;

  const boxCalls = {
    put: [] as { text: string; from: string | undefined }[],
    focus: 0,
    staged: [] as { file: File; prompt: string | undefined }[],
  };
  const handles = createBoxHandles();
  const handle: BoxHandle = {
    focus: () => {
      boxCalls.focus += 1;
    },
    put: (text, from) => {
      boxCalls.put.push({ text, from });
      return options.putResult ?? true;
    },
    ask: () => false,
    stageMarkup: (file, prompt) => {
      boxCalls.staged.push({ file, prompt });
      return options.stageMarkupResult ?? true;
    },
  };
  handles.attach(handle);

  const onNavigate = options.onNavigate ?? vi.fn();
  const ui = (props?: { activeUrl?: string | null; sessionId?: string }) => (
    <BoxHandlesContext value={handles}>
      <CodeBrowserTab
        sessionId={props?.sessionId ?? options.sessionId ?? "sess-1"}
        detectedUrl={options.detectedUrl ?? null}
        activeUrl={props?.activeUrl !== undefined ? props.activeUrl : (options.activeUrl ?? null)}
        onNavigate={onNavigate}
      />
    </BoxHandlesContext>
  );

  const view = render(ui());
  return {
    view,
    boxCalls,
    onNavigate,
    rerenderTab: (props: { activeUrl?: string | null; sessionId?: string }) =>
      view.rerender(ui(props)),
    user: userEvent.setup(),
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("extractLocalhostUrl", () => {
  it("extracts the last localhost or 127.0.0.1 URL and strips trailing punctuation", () => {
    expect(
      extractLocalhostUrl("started http://localhost:3000/ and ready at http://127.0.0.1:5173/app."),
    ).toBe("http://127.0.0.1:5173/app");
    expect(extractLocalhostUrl("no url here")).toBeNull();
  });
});

describe("CodeBrowserTab with native window.atlas.codeBrowser", () => {
  it("attaches a WebContentsView, syncs bounds via ResizeObserver, opens DevTools, and destroys on unmount", async () => {
    const observers: ResizeObserverCallback[] = [];
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(callback: ResizeObserverCallback) {
          observers.push(callback);
        }
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );

    const browser = makeFakeBrowser();
    const { view, user } = renderTab({
      browser,
      activeUrl: "http://localhost:3000",
    });

    await waitFor(() => expect(screen.getByRole("button", { name: "DevTools" })).toBeEnabled());
    expect(browser.attached[0]?.sessionId).toBe("sess-1");
    expect(browser.attached[0]?.url).toBe("http://localhost:3000");

    // Simulate the preview container reporting non-zero bounds.
    const slot = screen.getByTestId("code-browser-slot");
    vi.spyOn(slot, "getBoundingClientRect").mockReturnValue({
      x: 420,
      y: 96,
      left: 420,
      top: 96,
      right: 960,
      bottom: 716,
      width: 540,
      height: 620,
      toJSON: () => ({}),
    });
    await waitFor(() => expect(observers.length).toBeGreaterThan(0));
    act(() => {
      for (const callback of observers) callback([], {} as ResizeObserver);
    });
    await waitFor(() =>
      expect(browser.boundsUpdates).toContainEqual({
        viewId: "view-1",
        bounds: { x: 420, y: 96, width: 540, height: 620 },
      }),
    );

    // In-page navigation events keep the URL bar synced.
    act(() => {
      browser.emit({
        kind: "navigated",
        viewId: "view-1",
        url: "http://localhost:3000/settings",
        title: "Settings",
      });
    });
    expect(screen.getByRole("textbox", { name: "Preview URL" })).toHaveValue(
      "http://localhost:3000/settings",
    );

    // Reload calls bridge.reload.
    await user.click(screen.getByRole("button", { name: "Reload preview" }));
    expect(browser.reloaded).toEqual(["view-1"]);

    // DevTools calls bridge.openDevTools and reflects devtools event state.
    const devToolsButton = screen.getByRole("button", { name: "DevTools" });
    await user.click(devToolsButton);
    expect(browser.devToolsOpened).toEqual(["view-1"]);

    act(() => {
      browser.emit({ kind: "devtools", viewId: "view-1", open: true });
    });
    expect(devToolsButton).toHaveAttribute("aria-pressed", "true");

    // Unmount destroys the WebContentsView cleanly.
    view.unmount();
    await waitFor(() => expect(browser.destroyed).toEqual(["view-1"]));
  });

  it("captures live console/network/load errors, toggles the error tray, clears, and sends formatted errors to the composer", async () => {
    const browser = makeFakeBrowser();
    const { boxCalls, user } = renderTab({
      browser,
      activeUrl: "http://localhost:5173",
    });

    await waitFor(() => expect(screen.getByRole("button", { name: "DevTools" })).toBeEnabled());

    act(() => {
      browser.emit({
        kind: "console-error",
        viewId: "view-1",
        level: "error",
        message: "TypeError: cannot read properties of undefined",
        source: "http://localhost:5173/src/main.tsx",
        line: 18,
        timestamp: 1_700_000_000_000,
      });
      browser.emit({
        kind: "network-error",
        viewId: "view-1",
        method: "POST",
        url: "http://localhost:5173/api/save",
        statusCode: 500,
        errorText: "HTTP/1.1 500 Internal Server Error",
        timestamp: 1_700_000_001_000,
      });
      browser.emit({
        kind: "load-error",
        viewId: "view-1",
        url: "http://localhost:5173",
        errorCode: -102,
        errorDescription: "ERR_CONNECTION_REFUSED",
        timestamp: 1_700_000_002_000,
      });
    });

    // Atlas design rule: counts use middot ("Errors · 3"), never parentheses.
    const errorsToggle = screen.getByRole("button", { name: "Errors · 3" });
    expect(errorsToggle).toBeInTheDocument();

    // Toggle error tray open and inspect captured items.
    await user.click(errorsToggle);
    expect(screen.getByText(/TypeError: cannot read properties of undefined/)).toBeInTheDocument();
    expect(screen.getByText(/POST http:\/\/localhost:5173\/api\/save/)).toBeInTheDocument();
    expect(screen.getByText(/ERR_CONNECTION_REFUSED/)).toBeInTheDocument();

    // 1-click Send errors drops a crisp formatted summary into the active composer.
    await user.click(screen.getByRole("button", { name: "Send errors" }));
    expect(boxCalls.put).toHaveLength(1);
    expect(boxCalls.put[0]?.from).toBe("Browser preview");
    expect(boxCalls.put[0]?.text).toContain("http://localhost:5173");
    expect(boxCalls.put[0]?.text).toContain("TypeError: cannot read properties of undefined");
    expect(boxCalls.put[0]?.text).toContain("POST http://localhost:5173/api/save");
    expect(boxCalls.put[0]?.text).toContain("500");
    expect(boxCalls.focus).toBe(1);

    // Clear resets the error count.
    await user.click(screen.getByRole("button", { name: "Clear" }));
    expect(screen.getByRole("button", { name: "Errors" })).toBeInTheDocument();
  });

  it("buffers initial-load errors emitted before attach() resolves and flushes them once viewId arrives", async () => {
    const browser = makeFakeBrowser();
    let resolveAttach: ((result: { ok: true; viewId: string; url: string }) => void) | null = null;
    browser.bridge.attach = (params) => {
      browser.attached.push(params);
      return new Promise((resolve) => {
        resolveAttach = resolve;
      });
    };

    const { user } = renderTab({
      browser,
      activeUrl: "http://127.0.0.1:45765/",
    });

    // Simulate initial-load console error arriving over IPC before attach() resolves.
    act(() => {
      browser.emit({
        kind: "console-error",
        viewId: "view-early",
        level: "error",
        message: "ATLAS_PREVIEW_ERR_TEST",
        source: "http://127.0.0.1:45765/",
        line: 13,
        timestamp: 1_700_000_000_000,
      });
      browser.emit({
        kind: "console-error",
        viewId: "view-other",
        level: "error",
        message: "IGNORE_OTHER_VIEW",
        source: "http://127.0.0.1:9999/",
        line: 1,
        timestamp: 1_700_000_000_001,
      });
    });

    await act(async () => {
      resolveAttach?.({ ok: true, viewId: "view-early", url: "http://127.0.0.1:45765/" });
    });

    const errorsToggle = await screen.findByRole("button", { name: "Errors · 1" });
    await user.click(errorsToggle);
    expect(screen.getByText(/ATLAS_PREVIEW_ERR_TEST/)).toBeInTheDocument();
    expect(screen.queryByText(/IGNORE_OTHER_VIEW/)).not.toBeInTheDocument();
  });

  it("captures a PNG screenshot and stages it into the active composer via box.stageMarkup", async () => {
    const browser = makeFakeBrowser();
    const { boxCalls, user } = renderTab({
      browser,
      activeUrl: "http://localhost:3000",
    });

    await waitFor(() => expect(screen.getByRole("button", { name: "DevTools" })).toBeEnabled());

    await user.click(screen.getByRole("button", { name: "Screenshot" }));
    await waitFor(() => expect(browser.screenshots).toEqual(["view-1"]));
    expect(boxCalls.staged).toHaveLength(1);
    expect(boxCalls.staged[0]?.file.type).toBe("image/png");
    expect(boxCalls.staged[0]?.file.name).toMatch(/^browser-preview-.*\.png$/);
    expect(boxCalls.staged[0]?.prompt).toContain("http://localhost:3000");
  });

  it("hides the native view when no URL is loaded and navigates when URL changes", async () => {
    const browser = makeFakeBrowser();
    const { rerenderTab } = renderTab({
      browser,
      activeUrl: null,
    });

    // When empty, quick-launch buttons are visible and no active navigation runs yet.
    expect(screen.getByText("localhost:3000")).toBeInTheDocument();

    rerenderTab({ activeUrl: "http://localhost:3000" });
    await waitFor(() => expect(screen.getByRole("button", { name: "DevTools" })).toBeEnabled());

    rerenderTab({ activeUrl: null });
    await waitFor(() => expect(browser.hidden).toContain("view-1"));
  });
});

describe("CodeBrowserTab iframe fallback without window.atlas.codeBrowser", () => {
  it("uses allow-same-origin strictly for localhost and 127.0.0.1 URLs, and stricter sandbox for non-localhost", () => {
    const { rerenderTab } = renderTab({
      browser: null,
      activeUrl: "http://localhost:3000",
    });

    const localFrame = screen.getByTitle("Browser preview");
    expect(localFrame).toHaveAttribute(
      "sandbox",
      "allow-scripts allow-forms allow-popups allow-same-origin",
    );

    rerenderTab({ activeUrl: "http://127.0.0.1:5173/dashboard" });
    expect(screen.getByTitle("Browser preview")).toHaveAttribute(
      "sandbox",
      "allow-scripts allow-forms allow-popups allow-same-origin",
    );

    rerenderTab({ activeUrl: "https://example.com/docs" });
    expect(screen.getByTitle("Browser preview")).toHaveAttribute(
      "sandbox",
      "allow-scripts allow-forms allow-popups",
    );
  });
});
