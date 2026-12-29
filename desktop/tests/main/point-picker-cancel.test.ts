import { beforeEach, describe, expect, it, vi } from "vitest";

interface Deferred<T> {
  promise: Promise<T>;
  resolve(value: T): void;
}

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

class FakeOverlayWindow {
  static created: FakeOverlayWindow[] = [];
  shown = false;
  destroyed = false;
  private readonly handlers = new Map<string, ((...args: unknown[]) => void)[]>();
  private readonly titleHandlers: ((event: { preventDefault(): void }, title: string) => void)[] =
    [];

  webContents = {
    on: (name: string, listener: (event: { preventDefault(): void }, title: string) => void) => {
      if (name === "page-title-updated") {
        this.titleHandlers.push(listener);
      }
    },
  };

  constructor(readonly options: Record<string, unknown>) {
    FakeOverlayWindow.created.push(this);
  }

  setContentProtection() {}
  setAlwaysOnTop() {}
  setVisibleOnAllWorkspaces() {}

  on(name: string, listener: (...args: unknown[]) => void) {
    const list = this.handlers.get(name) ?? [];
    list.push(listener);
    this.handlers.set(name, list);
  }

  once(name: string, listener: (...args: unknown[]) => void) {
    this.on(name, listener);
  }

  loadURL() {
    for (const listener of this.handlers.get("ready-to-show") ?? []) listener();
    return Promise.resolve();
  }

  show() {
    this.shown = true;
  }

  focus() {}

  isDestroyed() {
    return this.destroyed;
  }

  destroy() {
    this.destroyed = true;
    this.shown = false;
    for (const listener of this.handlers.get("closed") ?? []) listener();
  }

  emitTitle(title: string) {
    for (const listener of this.titleHandlers) {
      listener({ preventDefault() {} }, title);
    }
  }
}

const fakeThumbnail = {
  isEmpty: () => false,
  getSize: () => ({ width: 1440, height: 900 }),
  crop: () => fakeThumbnail,
  resize: () => fakeThumbnail,
  toJPEG: () => Buffer.from("jpeg"),
};

const getSourcesMock = vi.fn<() => Promise<unknown[]>>();

vi.mock("electron", () => ({
  BrowserWindow: FakeOverlayWindow,
  desktopCapturer: {
    getSources: () => getSourcesMock(),
  },
  screen: {
    getCursorScreenPoint: () => ({ x: 400, y: 300 }),
    getDisplayNearestPoint: () => ({
      id: 1,
      scaleFactor: 1,
      bounds: { x: 0, y: 0, width: 1440, height: 900 },
    }),
  },
}));

const { createPointPicker } = await import("../../src/main/compose/point-picker");

describe("createPointPicker cancellation during async capture", () => {
  beforeEach(() => {
    FakeOverlayWindow.created = [];
    getSourcesMock.mockReset();
  });

  it("cancels cleanly while awaiting capture without creating or showing an overlay window", async () => {
    const capture = deferred<unknown[]>();
    const front = deferred<string | null>();
    getSourcesMock.mockReturnValue(capture.promise);

    const picker = createPointPicker(() => front.promise);
    const picking = picker.pick();

    picker.cancel();

    const settled = await Promise.race([
      picking.then((value) => ({ done: true as const, value })),
      new Promise<{ done: false }>((resolve) => setTimeout(() => resolve({ done: false }), 25)),
    ]);

    capture.resolve([{ display_id: "1", thumbnail: fakeThumbnail }]);
    front.resolve("Google Chrome");
    await new Promise((resolve) => setTimeout(resolve, 10));

    expect(settled).toEqual({ done: true, value: null });
    expect(FakeOverlayWindow.created).toHaveLength(0);
  });

  it("cancels an earlier in-flight pick when a second pick starts during capture", async () => {
    const capture1 = deferred<unknown[]>();
    const capture2 = deferred<unknown[]>();
    getSourcesMock.mockReturnValueOnce(capture1.promise).mockReturnValueOnce(capture2.promise);

    const picker = createPointPicker(async () => "Google Chrome");
    const first = picker.pick();
    const second = picker.pick();

    capture1.resolve([{ display_id: "1", thumbnail: fakeThumbnail }]);
    capture2.resolve([{ display_id: "1", thumbnail: fakeThumbnail }]);
    await new Promise((resolve) => setTimeout(resolve, 10));

    expect(await first).toBeNull();
    expect(FakeOverlayWindow.created).toHaveLength(1);

    picker.cancel();
    expect(await second).toBeNull();
    expect(FakeOverlayWindow.created.every((win) => win.isDestroyed())).toBe(true);
  });
});
