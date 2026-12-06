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
    },
  };
  const created = electron.hooks.get("web-contents-created");
  if (!created) throw new Error("nothing guards a new window's page");
  created({}, contents);
  return page;
}

const APP_PAGE = `${pathToFileURL(join(__dirname, "../../src/renderer/index.html")).href}#capsule`;
const OUTSIDE = "https://attacker.example/listen";

async function guarded() {
  const { guardEveryWindow } = await import("../../src/main/window-guards");
  guardEveryWindow();
  return aNewPage();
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
