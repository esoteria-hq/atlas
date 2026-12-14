// Offscreen Canvas capture for PreviewCanvas (src/main/canvas-render.ts).
import { describe, expect, it, vi } from "vitest";
import { hiddenWindowRenderer, renderCanvas } from "../../src/main/canvas-render";
import { answerer } from "../../src/main/device/asks";

const windows = vi.hoisted(() => ({ destroyed: 0 }));
vi.mock("electron", () => ({
  nativeTheme: { shouldUseDarkColors: true },
  BrowserWindow: class {
    readonly webContents = {
      on: () => {},
      setWindowOpenHandler: () => {},
      executeJavaScript: () => new Promise(() => {}),
      capturePage: () => new Promise(() => {}),
    };
    loadURL = () => new Promise(() => {});
    destroy = () => {
      windows.destroyed += 1;
    };
  },
}));

describe("canvas.render", () => {
  it("renders the module at the requested viewport and defaults to the desktop theme", async () => {
    const served: string[] = [];
    const captured: Array<{ url: string; width: number; height: number; theme: string }> = [];

    const result = await renderCanvas(
      {
        module: "exports.default = App;",
        width: 1280,
        height: 800,
        sources: { deals: { value: [1, 2], asOf: 100 } },
        pictures: { hero: "data:image/png;base64,AA==" },
      },
      {
        defaultTheme: () => "dark",
        serve: ({ module, theme }) => {
          served.push(`${theme}:${module}`);
          return "atlas-page://preview-1/";
        },
        renderer: {
          capture: async (url, opts) => {
            captured.push({ url, ...opts });
            return {
              png: new Uint8Array([137, 80, 78, 71]),
              width: opts.width,
              height: opts.height,
              contentHeight: 1120,
              error: null,
            };
          },
        },
      },
    );

    expect(served).toEqual(["dark:exports.default = App;"]);
    expect(captured).toEqual([
      { url: "atlas-page://preview-1/", width: 1280, height: 800, theme: "dark" },
    ]);
    expect(result).toEqual({
      media_type: "image/png",
      data: Buffer.from([137, 80, 78, 71]).toString("base64"),
      width: 1280,
      height: 800,
      content_height: 1120,
      theme: "dark",
    });
  });

  it("reports a Canvas Drawn error boundary message alongside the capture", async () => {
    const result = await renderCanvas(
      { module: "exports.default = Broken;", theme: "light", width: 420, height: 800 },
      {
        defaultTheme: () => "dark",
        serve: () => "atlas-page://preview-2/",
        renderer: {
          capture: async (_url, opts) => ({
            png: new Uint8Array([1, 2, 3]),
            width: opts.width,
            height: opts.height,
            contentHeight: 200,
            error: "This Canvas couldn't be drawn: boom",
          }),
        },
      },
    );

    expect(result.theme).toBe("light");
    expect(result.error).toBe("This Canvas couldn't be drawn: boom");
  });

  it("destroys its hidden window when capture times out", async () => {
    vi.useFakeTimers();
    try {
      const pending = renderCanvas(
        { module: "exports.default = Hung;", theme: "light", width: 800, height: 600 },
        {
          defaultTheme: () => "light",
          serve: () => "atlas-page://preview-3/",
          renderer: hiddenWindowRenderer,
        },
      );
      const caught = pending.catch((error: unknown) => error);
      await vi.advanceTimersByTimeAsync(30_000);
      expect(await caught).toBeInstanceOf(Error);
      expect(windows.destroyed).toBe(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("runs over the device line even when every user connector is switched off", async () => {
    const handle = answerer(() => [], {
      "canvas.render": async (params) => ({
        media_type: "image/png",
        data: "iVBORw0KGgo=",
        width: params.width ?? 1280,
        height: params.height ?? 800,
        content_height: 800,
        theme: params.theme ?? "dark",
      }),
    });

    const result = await handle({
      type: "ask",
      id: "ask-1",
      method: "canvas.render",
      params: { module: "exports.default = App;", width: 1280, height: 800 },
    });

    expect(result).toMatchObject({ media_type: "image/png", width: 1280, theme: "dark" });
  });
});
