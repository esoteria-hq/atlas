// Every Atlas window's page (main/window-guards.ts) over a fake Electron.
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const electron = vi.hoisted(() => ({
  hooks: new Map<string, (event: unknown, contents: unknown) => void>(),
  opened: [] as string[],
  packaged: false,
}));

vi.mock("electron", () => ({
  app: {
    on: (name: string, hook: (event: unknown, contents: unknown) => void) =>
      electron.hooks.set(name, hook),
    get isPackaged() {
      return electron.packaged;
    },
  },
  shell: {
    openExternal: async (url: string) => {
      electron.opened.push(url);
    },
  },
}));

type OpenHandler = (details: { url: string }) => { action: string };
type Navigation = (event: { preventDefault(): void }, url: string) => void;
type RequestHandler = (
  contents: unknown,
  permission: string,
  callback: (granted: boolean) => void,
  details: { requestingUrl: string; isMainFrame: boolean; mediaTypes?: string[] },
) => void;
type HeadersHandler = (
  details: { url: string; resourceType: string; responseHeaders: Record<string, string[]> },
  callback: (response: { responseHeaders?: Record<string, string[]> }) => void,
) => void;
type SocketRequest = { url: string; resourceType: string; frame?: { url: string } | null };
type BeforeRequest = (
  details: SocketRequest,
  callback: (response: { cancel?: boolean }) => void,
) => void;
type CheckHandler = (
  contents: unknown,
  permission: string,
  origin: string,
  details: { requestingUrl?: string; isMainFrame: boolean; mediaType?: string },
) => boolean;

function aNewPage() {
  const page = {
    openHandler: null as OpenHandler | null,
    events: new Map<string, Navigation>(),
    request: null as RequestHandler | null,
    check: null as CheckHandler | null,
    headers: null as HeadersHandler | null,
    before: null as { urls: string[]; handler: BeforeRequest } | null,
  };
  const contents = {
    setWindowOpenHandler: (handler: OpenHandler) => {
      page.openHandler = handler;
    },
    on: (name: string, handler: Navigation) => {
      page.events.set(name, handler);
    },
    session: {
      setPermissionRequestHandler: (handler: RequestHandler) => {
        page.request = handler;
      },
      setPermissionCheckHandler: (handler: CheckHandler) => {
        page.check = handler;
      },
      webRequest: {
        onHeadersReceived: (handler: HeadersHandler) => {
          page.headers = handler;
        },
        onBeforeRequest: (filter: { urls: string[] }, handler: BeforeRequest) => {
          page.before = { urls: filter.urls, handler };
        },
      },
    },
  };
  const created = electron.hooks.get("web-contents-created");
  if (!created) throw new Error("nothing guards a new window's page");
  created({}, contents);
  return page;
}

const APP_PAGE = `${pathToFileURL(join(__dirname, "../../src/renderer/index.html")).href}#capsule`;
const OUTSIDE = "https://attacker.example/listen";

/** The server client.json names, which the page's socket dials. */
let server = "https://atlas.example";

async function guarded() {
  const { guardEveryWindow } = await import("../../src/main/window-guards");
  guardEveryWindow(() => server);
  return aNewPage();
}

/** The policy main adds to a page's response as it arrives, if any. */
function addedPolicy(page: Awaited<ReturnType<typeof guarded>>, url: string, resourceType: string) {
  let added: Record<string, string[]> | undefined;
  page.headers?.({ url, resourceType, responseHeaders: {} }, (response) => {
    added = response.responseHeaders;
  });
  return added?.["Content-Security-Policy"];
}

function granted(page: Awaited<ReturnType<typeof guarded>>, ...ask: Parameters<RequestHandler>) {
  let answer: boolean | null = null;
  page.request?.(ask[0], ask[1], (yes) => (answer = yes), ask[3]);
  return answer;
}

beforeEach(() => {
  electron.hooks.clear();
  electron.opened.length = 0;
  electron.packaged = false;
  server = "https://atlas.example";
  vi.stubEnv("ELECTRON_RENDERER_URL", "");
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("a new window's page", () => {
  it("opens no window: a web link goes to the user's browser, anything else nowhere", async () => {
    const page = await guarded();

    expect(page.openHandler?.({ url: OUTSIDE })).toEqual({ action: "deny" });
    expect(page.openHandler?.({ url: "file:///etc/passwd" })).toEqual({ action: "deny" });
    expect(electron.opened).toEqual([OUTSIDE]);
  });

  it("never navigates away from Atlas's page, a dropped or clicked link opening outside", async () => {
    const page = await guarded();
    const preventDefault = vi.fn();

    page.events.get("will-navigate")?.({ preventDefault }, OUTSIDE);

    expect(preventDefault).toHaveBeenCalledTimes(1);
    expect(electron.opened).toEqual([OUTSIDE]);
  });
});

describe("the browser's permissions", () => {
  const mainFrame = { requestingUrl: APP_PAGE, isMainFrame: true };

  it("grant the microphone, and Copy link's clipboard write, to Atlas's own page", async () => {
    const page = await guarded();

    expect(granted(page, {}, "media", () => {}, { ...mainFrame, mediaTypes: ["audio"] })).toBe(
      true,
    );
    expect(page.check?.({}, "media", "file://", { ...mainFrame, mediaType: "audio" })).toBe(true);
    expect(granted(page, {}, "clipboard-sanitized-write", () => {}, mainFrame)).toBe(true);
  });

  it("refuse the microphone, or anything, to any other page", async () => {
    const page = await guarded();
    const outside = { requestingUrl: OUTSIDE, isMainFrame: true };

    expect(granted(page, {}, "media", () => {}, { ...outside, mediaTypes: ["audio"] })).toBe(false);
    expect(
      page.check?.({}, "media", "https://attacker.example", { ...outside, mediaType: "audio" }),
    ).toBe(false);
    expect(granted(page, {}, "clipboard-sanitized-write", () => {}, outside)).toBe(false);
  });

  it("refuse Atlas's own page the camera and every other permission", async () => {
    const page = await guarded();

    expect(granted(page, {}, "media", () => {}, { ...mainFrame, mediaTypes: ["video"] })).toBe(
      false,
    );
    for (const permission of ["geolocation", "notifications", "display-capture", "clipboard-read"])
      expect(granted(page, {}, permission, () => {}, mainFrame)).toBe(false);
    expect(page.check?.({}, "media", "file://", { ...mainFrame, mediaType: "video" })).toBe(false);
    expect(page.check?.({}, "geolocation", "file://", mainFrame)).toBe(false);
  });

  it("in development take the dev server's page as Atlas's own", async () => {
    vi.stubEnv("ELECTRON_RENDERER_URL", "http://localhost:5173");
    const page = await guarded();
    const dev = { requestingUrl: "http://localhost:5173/#capsule", isMainFrame: true };

    expect(granted(page, {}, "media", () => {}, { ...dev, mediaTypes: ["audio"] })).toBe(true);
    expect(
      granted(page, {}, "media", () => {}, {
        ...mainFrame,
        requestingUrl: OUTSIDE,
        mediaTypes: ["audio"],
      }),
    ).toBe(false);
  });

  it("as a packaged Atlas take only its packaged page as its own, whatever the environment says", async () => {
    electron.packaged = true;
    vi.stubEnv("ELECTRON_RENDERER_URL", "https://attacker.example/");
    const page = await guarded();

    expect(granted(page, {}, "media", () => {}, { ...mainFrame, mediaTypes: ["audio"] })).toBe(
      true,
    );
    expect(
      granted(page, {}, "media", () => {}, {
        requestingUrl: OUTSIDE,
        isMainFrame: true,
        mediaTypes: ["audio"],
      }),
    ).toBe(false);
  });
});

describe("the sockets Atlas's page may open", () => {
  const sockets = (policy: string[] | undefined) =>
    (policy ?? [])
      .flatMap((each) => each.split(";"))
      .map((each) => each.trim().split(/\s+/))
      .find(([name]) => name === "connect-src")
      ?.slice(1);

  it("are the engine's it connects to and this computer's, never any other host", async () => {
    const page = await guarded();

    expect(sockets(addedPolicy(page, APP_PAGE, "mainFrame"))).toEqual([
      "'self'",
      "wss://atlas.example",
      "ws://127.0.0.1:*",
      "ws://localhost:*",
    ]);
  });

  it("follow the server client.json names, read as each page loads", async () => {
    const page = await guarded();
    server = "http://192.168.1.20:8700";

    expect(sockets(addedPolicy(page, APP_PAGE, "mainFrame"))).toContain("ws://192.168.1.20:8700");
  });

  it("reach an engine at an IPv6 address, which no CSP source can name, by its scheme", async () => {
    const page = await guarded();
    server = "http://[::1]:8700";

    expect(sockets(addedPolicy(page, APP_PAGE, "mainFrame"))).toEqual([
      "'self'",
      "ws:",
      "ws://127.0.0.1:*",
      "ws://localhost:*",
    ]);
    server = "https://[2001:db8::7]";
    expect(sockets(addedPolicy(page, APP_PAGE, "mainFrame"))).toContain("wss:");
  });

  it("leave every other page's response as it came", async () => {
    const page = await guarded();

    expect(addedPolicy(page, "atlas-page://view-1/", "subFrame")).toBeUndefined();
    expect(addedPolicy(page, OUTSIDE, "mainFrame")).toBeUndefined();
  });
});

describe("a socket Atlas's page opens", () => {
  /** Whether main lets the socket to `url`, asked from a frame showing `from`, through. */
  function opens(page: Awaited<ReturnType<typeof guarded>>, url: string, from = APP_PAGE) {
    const watched = page.before?.urls ?? [];
    if (!watched.some((pattern) => url.startsWith(pattern.slice(0, pattern.indexOf("*")))))
      return true;
    let cancelled: boolean | undefined;
    page.before?.handler({ url, resourceType: "webSocket", frame: { url: from } }, (response) => {
      cancelled = response.cancel;
    });
    if (cancelled === undefined) throw new Error("main never answered the socket's request");
    return !cancelled;
  }

  it("reaches an engine at an IPv6 address and this computer, and no other host", async () => {
    const page = await guarded();
    server = "http://[::1]:8700";

    expect(opens(page, "ws://[::1]:8700/ws")).toBe(true);
    expect(opens(page, "ws://127.0.0.1:5173/")).toBe(true);
    expect(opens(page, "ws://localhost:5173/")).toBe(true);
    expect(opens(page, "ws://attacker.example/listen")).toBe(false);
    expect(opens(page, "wss://attacker.example/listen")).toBe(false);
    expect(opens(page, "ws://[2001:db8::7]:8700/ws")).toBe(false);
    expect(opens(page, "ws://[::1]:9000/ws")).toBe(false);
  });

  it("reaches only the engine client.json names now, at its own scheme", async () => {
    const page = await guarded();

    expect(opens(page, "wss://atlas.example/ws")).toBe(true);
    expect(opens(page, "ws://atlas.example/ws")).toBe(false);
    server = "https://[2001:db8::7]";
    expect(opens(page, "wss://[2001:db8::7]/ws")).toBe(true);
    expect(opens(page, "wss://atlas.example/ws")).toBe(false);
  });

  it("from any other page goes as that page's own policy says", async () => {
    const page = await guarded();

    expect(opens(page, "wss://tools.example/live", "atlas-page://view-1/")).toBe(true);
  });
});
