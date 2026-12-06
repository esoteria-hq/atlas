// A Canvas saved as a PDF: its sealed page printed and saved to Downloads under its title
// (src/main/canvas-pdf.ts). The hidden window's printing is Electron's; here a printer stands in.
import { mkdtemp, readdir, readFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, it, vi } from "vitest";
import { drawn, hiddenWindowPrinter, pdfName, saveCanvasPdf } from "../../src/main/canvas-pdf";
import { saveToDownloads } from "../../src/main/downloads";

/** Electron's hidden windows, each a page that never finishes loading. */
const windows = vi.hoisted(() => ({ destroyed: 0 }));
vi.mock("electron", () => ({
  BrowserWindow: class {
    readonly webContents = {
      on: () => {},
      setWindowOpenHandler: () => {},
      executeJavaScript: () => new Promise(() => {}),
      printToPDF: () => new Promise(() => {}),
    };
    loadURL = () => new Promise(() => {});
    destroy = () => {
      windows.destroyed += 1;
    };
  },
}));

it("prints the page the newest module draws and saves it to Downloads as the title's PDF", async () => {
  const downloads = await mkdtemp(join(tmpdir(), "atlas-downloads-"));
  const served: string[] = [];
  const printed: string[] = [];

  const saved = await saveCanvasPdf(
    { fileId: "canvas-v2", module: "exports.default = v2;", theme: "light", title: "Q4 pipeline" },
    {
      serve: ({ module, theme }) => {
        served.push(`${theme}:${module}`);
        return "atlas-page://page-1/";
      },
      printer: {
        print: async (url) => {
          printed.push(url);
          return new TextEncoder().encode("%PDF-1.7 the Q4 pipeline");
        },
      },
      save: (name, bytes) => saveToDownloads(downloads, name, bytes),
    },
  );

  expect(saved).toBe(join(downloads, "Q4 pipeline.pdf"));
  expect(served).toEqual(["light:exports.default = v2;"]);
  expect(printed).toEqual(["atlas-page://page-1/"]);
  expect(await readdir(downloads)).toEqual(["Q4 pipeline.pdf"]);
  expect(await readFile(join(downloads, "Q4 pipeline.pdf"), "utf8")).toContain("%PDF");
});

it("says it couldn't when the page doesn't print", async () => {
  const save = vi.fn(async () => "/Downloads/Q4.pdf");

  const saved = await saveCanvasPdf(
    { fileId: "canvas-v1", module: "", theme: "dark", title: "Q4" },
    {
      serve: () => "atlas-page://page-1/",
      printer: { print: async () => Promise.reject(new Error("crashed")) },
      save,
    },
  );

  expect(saved).toBeNull();
  expect(save).not.toHaveBeenCalled();
});

it("names the PDF for its title, without what a file name can't hold", () => {
  expect(pdfName("Q4: pipeline / west")).toBe("Q4 pipeline west.pdf");
  expect(pdfName("")).toBe("Canvas.pdf");
});

it("waits for the kit to draw before printing, and prints anyway once it has waited enough", async () => {
  let reads = 0;
  expect(await drawn(async () => (++reads >= 3 ? 1 : 0), 2_000)).toBe(true);
  expect(reads).toBe(3);
  expect(await drawn(async () => 0, 150)).toBe(false);
});

it("says it couldn't, and closes its hidden window, when a page never finishes drawing", async () => {
  vi.useFakeTimers();
  try {
    const save = vi.fn(async () => "/Downloads/Q4.pdf");
    const saving = saveCanvasPdf(
      { fileId: "canvas-v1", module: "", theme: "light", title: "Q4" },
      { serve: () => "atlas-page://page-1/", printer: hiddenWindowPrinter, save },
    );

    await vi.advanceTimersByTimeAsync(30_000);

    expect(await saving).toBeNull();
    expect(windows.destroyed).toBe(1);
    expect(save).not.toHaveBeenCalled();
  } finally {
    vi.useRealTimers();
  }
});
