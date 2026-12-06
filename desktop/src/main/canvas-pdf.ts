// A Canvas as a PDF of the version it shows (.scratch/files-and-documents/issues/19): its sealed
// page (canvas-frames.ts, on its atlas-page: address) drawn in a hidden window that runs nothing
// but it and goes nowhere else, printed once the kit has drawn it, and saved to Downloads.
import { BrowserWindow } from "electron";
import type { ShownCanvas } from "../preload/bridge";
import { within } from "./within";
import { canvasesEdge } from "../preload/edges/pages";
import { answer } from "./answer";
import { canvasPage, canvasRuntime, isShownCanvas } from "./canvas-frames";
import { saveToDownloads } from "./downloads";
import type { SealedPages } from "./sealed-pages";

/** The longest the kit may take to draw a Canvas before it prints as it is. */
const DRAWN_MS = 5_000;

/** The longest a Canvas's page may take to load, draw and print before its PDF fails. */
const PRINT_MS = 30_000;

export interface Printer {
  /** The page at `url`, drawn, as PDF bytes. */
  print(url: string): Promise<Uint8Array>;
}

/** Prints a Canvas's page in a hidden, sandboxed window of its own, closed once it has printed or
 * failed to within `PRINT_MS`. */
export const hiddenWindowPrinter: Printer = {
  async print(url) {
    const window = new BrowserWindow({
      show: false,
      width: 1100,
      height: 1400,
      webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false },
    });
    const page = window.webContents;
    page.on("will-navigate", (event) => event.preventDefault());
    page.setWindowOpenHandler(() => ({ action: "deny" }));
    try {
      const pdf = await within(printed(window, url), PRINT_MS);
      if (pdf === null) throw new Error(`Not printed in ${PRINT_MS} ms`);
      return pdf;
    } finally {
      window.destroy();
    }
  },
};

async function printed(window: BrowserWindow, url: string): Promise<Uint8Array> {
  await window.loadURL(url);
  await drawn(() =>
    window.webContents.executeJavaScript(
      'document.getElementById("canvas")?.childElementCount ?? 0',
    ),
  );
  return await window.webContents.printToPDF({ printBackground: true, pageSize: "Letter" });
}

/** Waits until the kit has put the Canvas in its root, or gives up waiting. */
export async function drawn(children: () => Promise<unknown>, most = DRAWN_MS): Promise<boolean> {
  const until = Date.now() + most;
  while (Date.now() < until) {
    if (Number(await children()) > 0) return true;
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  return false;
}

/** `title` as a PDF's name: what a file name can't hold dropped. */
export function pdfName(title: string): string {
  const printable = [...title].filter((letter) => letter >= " ").join("");
  const named =
    printable
      .replace(/[\\/:*?"<>|]+/g, " ")
      .replace(/\s+/g, " ")
      .trim() || "Canvas";
  return `${named.slice(0, 120)}.pdf`;
}

/** The Canvas drawn as it shows, printed and saved to Downloads as `title`'s PDF: the path of the
 * copy, or null when it couldn't be. `serve` gives its sealed page's address. */
export async function saveCanvasPdf(
  canvas: ShownCanvas & { title: string },
  {
    serve,
    printer,
    save,
  }: {
    serve: (canvas: ShownCanvas) => string;
    printer: Printer;
    save: (name: string, bytes: Uint8Array) => Promise<string | null>;
  },
): Promise<string | null> {
  try {
    const pdf = await printer.print(serve(canvas));
    return await save(pdfName(canvas.title), pdf);
  } catch {
    return null;
  }
}

/** window.atlas.canvases (preload/edges/pages.ts): each drawn in a sealed page kept in `pages`, and
 * a PDF of one saved to this computer's Downloads. */
export function answerCanvases(pages: SealedPages, downloads: () => string): void {
  const serve = ({ module, theme, sources, pictures }: ShownCanvas) =>
    pages.serve(canvasPage(canvasRuntime(), module, theme, { sources, pictures }));
  answer(canvasesEdge, {
    serve: (_event, canvas: unknown) => {
      if (!isShownCanvas(canvas)) throw new Error("Not a Canvas.");
      return serve(canvas);
    },
    savePdf: (_event, canvas: unknown) =>
      isShownCanvas(canvas) && "title" in canvas && typeof canvas.title === "string"
        ? saveCanvasPdf(
            { ...canvas, title: canvas.title },
            {
              serve,
              printer: hiddenWindowPrinter,
              save: (name, bytes) => saveToDownloads(downloads(), name, bytes),
            },
          )
        : null,
  });
}
