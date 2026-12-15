// Offscreen Canvas capture: draws a compiled Canvas module in a hidden, sandboxed Electron window
// and returns its PNG plus measured layout height and any Drawn error-boundary message.
import { BrowserWindow, nativeTheme } from "electron";
import type { CanvasRenderParams, CanvasRenderResult } from "../contract/generated";
import type { ShownCanvas } from "../preload/bridge";
import type { CanvasTheme } from "../shared/canvas-theme";
import { canvasPage, canvasRuntime } from "./canvas-frames";
import { drawn } from "./canvas-pdf";
import type { DeviceHandlers } from "./device/asks";
import { DeviceRefused } from "./device/asks";
import type { SealedPages } from "./sealed-pages";
import { within } from "./within";

const RENDER_MS = 30_000;
const ERROR_PREFIX = "This Canvas couldn't be drawn:";

interface CapturedCanvas {
  png: Uint8Array;
  width: number;
  height: number;
  contentHeight: number;
  error: string | null;
}

interface CanvasRenderer {
  capture(
    url: string,
    opts: { width: number; height: number; theme: CanvasTheme },
  ): Promise<CapturedCanvas>;
}

export const hiddenWindowRenderer: CanvasRenderer = {
  async capture(url, { width, height, theme }) {
    const window = new BrowserWindow({
      show: false,
      width,
      height,
      useContentSize: true,
      backgroundColor: theme === "dark" ? "#0d0d0d" : "#ffffff",
      webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false },
    });
    const page = window.webContents;
    page.on("will-navigate", (event) => event.preventDefault());
    page.setWindowOpenHandler(() => ({ action: "deny" }));
    try {
      const captured = await within(capturedFrom(window, url, width, height), RENDER_MS);
      if (captured === null) throw new Error(`Not rendered in ${RENDER_MS} ms`);
      return captured;
    } finally {
      window.destroy();
    }
  },
};

async function capturedFrom(
  window: BrowserWindow,
  url: string,
  width: number,
  height: number,
): Promise<CapturedCanvas> {
  await window.loadURL(url);
  await drawn(() =>
    window.webContents.executeJavaScript(
      'document.getElementById("canvas")?.childElementCount ?? 0',
    ),
  );
  const rawMeasured: unknown = await window.webContents.executeJavaScript(
    `new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => {
      const err = document.querySelector("#canvas .ac-text")?.textContent?.trim() ?? "";
      resolve({
        contentHeight: Math.ceil(document.documentElement.scrollHeight || 0),
        error: err.startsWith(${JSON.stringify(ERROR_PREFIX)}) ? err : null,
      });
    })))`,
  );
  const measured = readMeasured(rawMeasured, height);
  const image = await window.webContents.capturePage();
  const png = image.toPNG();
  return {
    png,
    width,
    height,
    contentHeight: measured.contentHeight,
    error: measured.error,
  };
}

function readMeasured(
  raw: unknown,
  fallbackHeight: number,
): { contentHeight: number; error: string | null } {
  if (typeof raw !== "object" || raw === null) {
    return { contentHeight: fallbackHeight, error: null };
  }
  const rawHeight = "contentHeight" in raw ? raw.contentHeight : undefined;
  const rawError = "error" in raw ? raw.error : undefined;
  const contentHeight =
    typeof rawHeight === "number" && Number.isFinite(rawHeight) ? rawHeight : fallbackHeight;
  const error = typeof rawError === "string" && rawError.length > 0 ? rawError : null;
  return { contentHeight, error };
}

export async function renderCanvas(
  params: CanvasRenderParams,
  {
    serve,
    renderer,
    defaultTheme,
  }: {
    serve: (canvas: ShownCanvas) => string;
    renderer: CanvasRenderer;
    defaultTheme: () => CanvasTheme;
  },
): Promise<CanvasRenderResult> {
  const theme: CanvasTheme = params.theme ?? defaultTheme();
  const width = params.width ?? 1280;
  const height = params.height ?? 800;
  const url = serve({
    fileId: "preview",
    module: params.module,
    theme,
    ...(params.sources !== undefined && { sources: params.sources }),
    ...(params.pictures !== undefined && { pictures: params.pictures }),
  });
  const captured = await renderer.capture(url, { width, height, theme });
  return {
    media_type: "image/png",
    data: Buffer.from(captured.png).toString("base64"),
    width: captured.width,
    height: captured.height,
    content_height: captured.contentHeight,
    theme,
    ...(captured.error !== null && { error: captured.error }),
  };
}

export function canvasRenderHandler(
  pages: SealedPages,
  renderer: CanvasRenderer = hiddenWindowRenderer,
  defaultTheme: () => CanvasTheme = () => (nativeTheme.shouldUseDarkColors ? "dark" : "light"),
): Pick<DeviceHandlers, "canvas.render"> {
  const serve = ({ module, theme, sources, pictures }: ShownCanvas) =>
    pages.serve(
      canvasPage(canvasRuntime(), module, theme, {
        ...(sources !== undefined && { sources }),
        ...(pictures !== undefined && { pictures }),
      }),
    );
  return {
    "canvas.render": async (params) => {
      try {
        return await renderCanvas(params, { serve, renderer, defaultTheme });
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error);
        throw new DeviceRefused("failed", `Atlas couldn't render this Canvas: ${message}`);
      }
    },
  };
}
