// Draws a page Atlas wrote as a still picture: an offscreen, sandboxed window that loads nothing
// and goes nowhere, at twice the page's size whatever screen this computer has.
import { BrowserWindow, type WebContents } from "electron";
import type { PictureParts, PictureRenderParams, PictureRenderResult } from "../contract/generated";
import { isRecord } from "../shared/narrow";
import type { DeviceHandlers } from "./device/asks";
import { DeviceRefused } from "./device/asks";
import { withPictureFonts } from "./picture-fonts";
import { PARTS } from "./picture-parts";
import { WORDS } from "./picture-words";
import type { SealedPages } from "./sealed-pages";
import { within } from "./within";

/** The longest a page may go on drawing after it loads (its `window.drawing` promise). */
const DRAWING_MS = 45_000;
const RENDER_MS = 60_000;
/** The picture has this many pixels to each of the page's. */
const SCALE = 2;
/** The window is this part of the page's size, its pixels as much denser, since the system cuts a
 * window to the screen it is on. */
const SHRUNK = 0.5;
/** The engine's socket takes 16 MB a message, and base64 adds a third. */
const MOST_PNG_BYTES = 8 * 1024 * 1024;
const MOST_ERRORS = 5;

// Runs in the page: waits for its fonts and its own drawing, then finds the words its edge cuts.
const SETTLE = `(async () => {
  await document.fonts.ready;
  let unfinished = false;
  if (window.drawing) {
    const late = new Promise((resolve) => setTimeout(() => resolve("late"), ${DRAWING_MS}));
    unfinished = (await Promise.race([Promise.resolve(window.drawing).catch(() => {}), late])) === "late";
  }
  await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const cut = new Set();
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const words = walk.currentNode.textContent.trim();
    if (!words || walk.currentNode.parentElement.closest("script,style,defs,title,desc")) continue;
    const range = document.createRange();
    range.selectNodeContents(walk.currentNode);
    const box = range.getBoundingClientRect();
    if (box.width === 0) continue;
    if (box.left < -2 || box.top < -2 || box.right > innerWidth + 2 || box.bottom > innerHeight + 2)
      cut.add(words.slice(0, 80));
  }
  return { unfinished, cutOff: [...cut].slice(0, 10) };
})()`;

interface PictureRenderer {
  draw(url: string, size: { width: number; height: number }): Promise<PictureRenderResult>;
}

export const offscreenPictureRenderer: PictureRenderer = {
  async draw(url, { width, height }) {
    const window = new BrowserWindow({
      show: false,
      width: Math.round(width * SHRUNK),
      height: Math.round(height * SHRUNK),
      useContentSize: true,
      frame: false,
      backgroundColor: "#ffffff",
      webPreferences: {
        sandbox: true,
        contextIsolation: true,
        nodeIntegration: false,
        zoomFactor: SHRUNK,
        offscreen: { deviceScaleFactor: SCALE / SHRUNK },
      },
    });
    const page = window.webContents;
    page.on("will-navigate", (event) => event.preventDefault());
    page.setWindowOpenHandler(() => ({ action: "deny" }));
    try {
      const picture = await within(drawnBy(page, url, { width, height }), RENDER_MS);
      if (picture === null) throw new Error(`it took longer than ${RENDER_MS / 1000} seconds`);
      return picture;
    } finally {
      window.destroy();
    }
  },
};

async function drawnBy(
  page: WebContents,
  url: string,
  asked: { width: number; height: number },
): Promise<PictureRenderResult> {
  const errors = new Set<string>();
  page.on("console-message", ({ level, message }) => {
    // Chromium grumbles about the sealed policy's own `webrtc` line on every page.
    if (level !== "error" || message.startsWith("Unrecognized Content-Security-Policy")) return;
    if (errors.size < MOST_ERRORS) errors.add(message.slice(0, 300));
  });
  await page.loadURL(url);
  const settled = readSettled(await page.executeJavaScript(SETTLE));
  const words = readWords(await page.executeJavaScript(WORDS));
  // CDP's own screenshot leaves out canvases drawn on the graphics card; this keeps them.
  const image = await page.capturePage();
  const { width, height } = image.getSize();
  if (width !== asked.width * SCALE || height !== asked.height * SCALE) {
    throw new Error(`it came out ${width} by ${height} pixels, not the size asked for`);
  }
  // After the picture, since finding the parts makes every named thing reachable by the pointer.
  const parts = readParts(await page.executeJavaScript(PARTS));
  const png = image.toPNG();
  const small = png.length <= MOST_PNG_BYTES;
  return {
    media_type: small ? "image/png" : "image/jpeg",
    data: (small ? png : image.toJPEG(94)).toString("base64"),
    errors: [...errors],
    cut_off: settled.cutOff,
    unfinished: settled.unfinished,
    words,
    ...(parts && { parts }),
  };
}

/** The page's own answer, which its scripts could have forged: anything odd is no parts at all. */
function readParts(raw: unknown): PictureParts | null {
  if (!isRecord(raw)) return null;
  const { names, within, columns, rows, runs } = raw;
  if (typeof columns !== "number" || typeof rows !== "number") return null;
  if (!Array.isArray(names) || !Array.isArray(within) || !Array.isArray(runs)) return null;
  const words = names.filter((name): name is string => typeof name === "string");
  const counts = runs.filter((run): run is number => Number.isInteger(run) && run >= 0);
  const wholes = within.filter((one): one is number => Number.isInteger(one) && one >= 0);
  if (words.length !== names.length || wholes.length !== names.length) return null;
  if (counts.length !== runs.length) return null;
  const cells = counts.reduce((sum, run, at) => (at % 2 ? sum + run : sum), 0);
  if (cells !== columns * rows) return null;
  return { names: words, within: wholes, columns, rows, runs: counts };
}

/** As forgeable as the parts: lines of words, no more and no longer than the page was asked for. */
const readWords = (raw: unknown): string[] =>
  (Array.isArray(raw) ? raw : [])
    .filter((line): line is string => typeof line === "string" && line !== "")
    .slice(0, 200)
    .map((line) => line.slice(0, 200));

function readSettled(raw: unknown): { unfinished: boolean; cutOff: string[] } {
  if (!isRecord(raw)) return { unfinished: false, cutOff: [] };
  const cut = Array.isArray(raw["cutOff"]) ? raw["cutOff"] : [];
  return {
    unfinished: raw["unfinished"] === true,
    cutOff: cut.filter((words): words is string => typeof words === "string"),
  };
}

export function pictureRenderHandler(
  pages: SealedPages,
  renderer: PictureRenderer = offscreenPictureRenderer,
): Pick<DeviceHandlers, "picture.render"> {
  return {
    "picture.render": async ({ html, width, height }: PictureRenderParams) => {
      try {
        return await renderer.draw(pages.serve(withPictureFonts(html)), { width, height });
      } catch (error) {
        const why = error instanceof Error ? error.message : String(error);
        throw new DeviceRefused("failed", `Atlas couldn't draw this picture: ${why}`);
      }
    },
  };
}
