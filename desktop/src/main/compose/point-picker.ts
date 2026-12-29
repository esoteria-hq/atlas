// Point and Chat screen picker: captures the active display before showing a transparent
// click-or-drag overlay, then crops the chosen rectangle for Compose.
import { BrowserWindow, desktopCapturer, screen, type NativeImage } from "electron";
import type { ComposePicture } from "../../contract/generated";
import type { Bounds } from "./capture-ring";

export const CLICK_BOX_WIDTH = 420;
export const CLICK_BOX_HEIGHT = 260;
const DRAG_THRESHOLD_PX = 12;
const MIN_PICK_PX = 24;
const MAX_CROP_EDGE = 1600;
const THUMB_MAX_WIDTH = 160;
const PICK_TITLE_PREFIX = "__ATLAS_PICK__:";
const CANCEL_TITLE = "__ATLAS_CANCEL__";

interface LocalRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface PickedRegion {
  /** Cropped screenshot ready for compose.submit. */
  image: ComposePicture;
  /** Compact JPEG data URL shown in the capsule prompt sheet. */
  thumbnail: string;
  /** Global screen bounds of the chosen rectangle. */
  bounds: Bounds;
  /** Short human label for what was picked. */
  label: string;
  /** Frontmost app name when known. */
  app: string | null;
}

export interface PointPickerPort {
  pick(): Promise<PickedRegion | null>;
  cancel(): void;
}

type PickerSignal = { kind: "cancel" } | { kind: "pick"; rect: LocalRect };

/** Turns a click or drag in display-local CSS pixels into a clamped rectangle. */
export function resolvePickedRect(
  raw: LocalRect,
  displaySize: { width: number; height: number },
): LocalRect {
  const maxW = Math.max(MIN_PICK_PX, Math.round(displaySize.width));
  const maxH = Math.max(MIN_PICK_PX, Math.round(displaySize.height));
  const isDrag = raw.width >= DRAG_THRESHOLD_PX || raw.height >= DRAG_THRESHOLD_PX;
  const width = Math.min(
    maxW,
    Math.max(MIN_PICK_PX, Math.round(isDrag ? raw.width : CLICK_BOX_WIDTH)),
  );
  const height = Math.min(
    maxH,
    Math.max(MIN_PICK_PX, Math.round(isDrag ? raw.height : CLICK_BOX_HEIGHT)),
  );
  const rawX = isDrag ? raw.x : raw.x - width / 2;
  const rawY = isDrag ? raw.y : raw.y - height / 2;
  const x = Math.max(0, Math.min(maxW - width, Math.round(rawX)));
  const y = Math.max(0, Math.min(maxH - height, Math.round(rawY)));
  return { x, y, width, height };
}

/** Parses one-way picker signals carried via document.title from the sandboxed overlay. */
export function parsePickerTitle(title: string): PickerSignal | null {
  if (title === CANCEL_TITLE) return { kind: "cancel" };
  if (!title.startsWith(PICK_TITLE_PREFIX)) return null;
  try {
    const parsed: unknown = JSON.parse(title.slice(PICK_TITLE_PREFIX.length));
    if (
      typeof parsed !== "object" ||
      parsed === null ||
      !("x" in parsed) ||
      !("y" in parsed) ||
      !("width" in parsed) ||
      !("height" in parsed)
    )
      return null;
    const x = Number(parsed.x);
    const y = Number(parsed.y);
    const width = Number(parsed.width);
    const height = Number(parsed.height);
    if (![x, y, width, height].every(Number.isFinite)) return null;
    if (width < 0 || height < 0) return null;
    return { kind: "pick", rect: { x, y, width, height } };
  } catch {
    return null;
  }
}

function pickerLabel(app: string | null, rect: LocalRect): string {
  const size = `${Math.round(rect.width)} × ${Math.round(rect.height)}`;
  return app ? `${app} · ${size}` : `Selected area · ${size}`;
}

const ATLAS_RETICLE_CURSOR = `url("data:image/svg+xml,${encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" width="28" height="28" viewBox="0 0 28 28">' +
    '<circle cx="14" cy="14" r="8" fill="none" stroke="#09090d" stroke-opacity="0.72" stroke-width="3"/>' +
    '<path d="M14 2v5M14 21v5M2 14h5M21 14h5" stroke="#09090d" stroke-opacity="0.72" stroke-width="3" stroke-linecap="round"/>' +
    '<circle cx="14" cy="14" r="8" fill="none" stroke="#edebf0" stroke-width="1.5"/>' +
    '<path d="M14 2v5M14 21v5M2 14h5M21 14h5" stroke="#edebf0" stroke-width="1.5" stroke-linecap="round"/>' +
    '<circle cx="14" cy="14" r="2.5" fill="#6c85ff" stroke="#09090d" stroke-width="0.9"/>' +
    "</svg>",
)}") 14 14, crosshair`;

export const PICKER_PAGE = `<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  html, body {
    margin: 0;
    padding: 0;
    width: 100%;
    height: 100%;
    overflow: hidden;
    background: rgba(9, 9, 13, 0.14);
    cursor: ${ATLAS_RETICLE_CURSOR};
    user-select: none;
    -webkit-user-select: none;
    font-family: system-ui, -apple-system, sans-serif;
  }
  .banner {
    position: fixed;
    top: 20px;
    left: 50%;
    transform: translateX(-50%);
    background: rgba(9, 9, 13, 0.92);
    color: #edebf0;
    padding: 7px 14px;
    border-radius: 999px;
    font-size: 12.5px;
    font-weight: 500;
    display: inline-flex;
    align-items: center;
    gap: 8px;
    box-shadow: inset 0 0 0 1px rgba(237, 235, 240, 0.35), 0 8px 24px rgba(9, 9, 13, 0.32);
    pointer-events: none;
    white-space: nowrap;
  }
  .banner kbd {
    background: rgba(255, 255, 255, 0.16);
    padding: 1px 6px;
    border-radius: 4px;
    font: 600 11px/1.3 ui-monospace, monospace;
  }
  .box {
    position: fixed;
    display: none;
    border: 2px solid #6c85ff;
    background: rgba(108, 133, 255, 0.14);
    border-radius: 8px;
    box-shadow: 0 0 0 1px rgba(9, 9, 13, 0.25), 0 10px 28px -10px rgba(108, 133, 255, 0.55);
    pointer-events: none;
  }
  .size {
    position: fixed;
    display: none;
    background: #09090d;
    color: #edebf0;
    padding: 3px 8px;
    border-radius: 999px;
    font: 600 11px/1.3 ui-monospace, monospace;
    box-shadow: 0 4px 12px rgba(9, 9, 13, 0.35);
    pointer-events: none;
    white-space: nowrap;
  }
</style>
</head>
<body>
  <div class="banner">Click a spot or drag a box to ask Atlas <kbd>Esc</kbd></div>
  <div class="box" id="box"></div>
  <div class="size" id="size"></div>
  <script>
    const box = document.getElementById("box");
    const size = document.getElementById("size");
    let start = null;
    let done = false;

    function finish(title) {
      if (done) return;
      done = true;
      document.title = title;
    }

    function draw(x1, y1, x2, y2) {
      const left = Math.min(x1, x2);
      const top = Math.min(y1, y2);
      const width = Math.abs(x2 - x1);
      const height = Math.abs(y2 - y1);
      if (width < ${DRAG_THRESHOLD_PX} && height < ${DRAG_THRESHOLD_PX}) {
        box.style.display = "none";
        size.style.display = "none";
        return;
      }
      box.style.display = "block";
      box.style.left = left + "px";
      box.style.top = top + "px";
      box.style.width = width + "px";
      box.style.height = height + "px";
      size.style.display = "block";
      size.textContent = Math.round(width) + " x " + Math.round(height);
      size.style.left = Math.min(window.innerWidth - 96, left) + "px";
      size.style.top = Math.max(8, top - 26) + "px";
    }

    window.addEventListener("pointerdown", (event) => {
      if (event.button === 2) {
        finish("${CANCEL_TITLE}");
        return;
      }
      if (event.button !== 0) return;
      start = { x: event.clientX, y: event.clientY };
      draw(start.x, start.y, start.x, start.y);
    });

    window.addEventListener("pointermove", (event) => {
      if (!start) return;
      draw(start.x, start.y, event.clientX, event.clientY);
    });

    window.addEventListener("pointerup", (event) => {
      if (!start || event.button !== 0) return;
      const left = Math.min(start.x, event.clientX);
      const top = Math.min(start.y, event.clientY);
      const width = Math.abs(event.clientX - start.x);
      const height = Math.abs(event.clientY - start.y);
      const payload =
        width < ${DRAG_THRESHOLD_PX} && height < ${DRAG_THRESHOLD_PX}
          ? { x: event.clientX, y: event.clientY, width: 0, height: 0 }
          : { x: left, y: top, width, height };
      finish("${PICK_TITLE_PREFIX}" + JSON.stringify(payload));
    });

    window.addEventListener("contextmenu", (event) => {
      event.preventDefault();
      finish("${CANCEL_TITLE}");
    });

    window.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        finish("${CANCEL_TITLE}");
      }
    });
  </script>
</body>
</html>`;

function cropCapturedScreen(
  full: NativeImage,
  rect: LocalRect,
  displayBounds: Bounds,
): { image: ComposePicture; thumbnail: string } | null {
  const fullSize = full.getSize();
  if (fullSize.width <= 0 || fullSize.height <= 0) return null;
  const scaleX = fullSize.width / Math.max(1, displayBounds.width);
  const scaleY = fullSize.height / Math.max(1, displayBounds.height);
  const cropX = Math.max(0, Math.min(fullSize.width - 1, Math.round(rect.x * scaleX)));
  const cropY = Math.max(0, Math.min(fullSize.height - 1, Math.round(rect.y * scaleY)));
  const cropW = Math.max(1, Math.min(fullSize.width - cropX, Math.round(rect.width * scaleX)));
  const cropH = Math.max(1, Math.min(fullSize.height - cropY, Math.round(rect.height * scaleY)));
  let cropped = full.crop({ x: cropX, y: cropY, width: cropW, height: cropH });
  const size = cropped.getSize();
  const longest = Math.max(size.width, size.height);
  if (longest > MAX_CROP_EDGE) {
    const ratio = MAX_CROP_EDGE / longest;
    cropped = cropped.resize({
      width: Math.max(1, Math.round(size.width * ratio)),
      height: Math.max(1, Math.round(size.height * ratio)),
      quality: "good",
    });
  }
  const finalSize = cropped.getSize();
  const jpeg = cropped.toJPEG(85);
  const thumbWidth = Math.min(THUMB_MAX_WIDTH, finalSize.width);
  const thumbHeight = Math.max(1, Math.round((finalSize.height * thumbWidth) / finalSize.width));
  const thumbJpeg = cropped
    .resize({ width: thumbWidth, height: thumbHeight, quality: "good" })
    .toJPEG(75);
  return {
    image: {
      data: jpeg.toString("base64"),
      media_type: "image/jpeg",
    },
    thumbnail: `data:image/jpeg;base64,${thumbJpeg.toString("base64")}`,
  };
}

export function createPointPicker(frontmostApp: () => Promise<string | null>): PointPickerPort {
  let activeOverlay: BrowserWindow | null = null;
  let cancelActive: (() => void) | null = null;
  let generation = 0;

  const closeOverlay = () => {
    const win = activeOverlay;
    activeOverlay = null;
    if (win && !win.isDestroyed()) win.destroy();
  };

  return {
    cancel() {
      generation += 1;
      cancelActive?.();
      cancelActive = null;
      closeOverlay();
    },
    async pick(): Promise<PickedRegion | null> {
      this.cancel();
      const currentGeneration = generation;
      const display = screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
      const scale = display.scaleFactor || 1;
      let cancelCapture: (() => void) | null = null;
      const cancelled = new Promise<null>((resolve) => {
        cancelCapture = () => resolve(null);
      });
      cancelActive = cancelCapture;
      const captured = await Promise.race([
        Promise.all([
          desktopCapturer
            .getSources({
              types: ["screen"],
              thumbnailSize: {
                width: Math.max(1, Math.round(display.bounds.width * scale)),
                height: Math.max(1, Math.round(display.bounds.height * scale)),
              },
            })
            .catch(() => []),
          frontmostApp().catch(() => null),
        ]),
        cancelled,
      ]);
      if (cancelActive === cancelCapture) cancelActive = null;
      if (!captured || currentGeneration !== generation) return null;
      const [sources, appName] = captured;
      const source =
        sources.find((each) => each.display_id === String(display.id)) ?? sources[0] ?? null;
      if (!source || source.thumbnail.isEmpty()) return null;

      const selected = await new Promise<LocalRect | null>((resolve) => {
        let settled = false;
        const finish = (rect: LocalRect | null) => {
          if (settled) return;
          settled = true;
          cancelActive = null;
          closeOverlay();
          resolve(rect);
        };
        cancelActive = () => finish(null);

        const overlay = new BrowserWindow({
          x: display.bounds.x,
          y: display.bounds.y,
          width: display.bounds.width,
          height: display.bounds.height,
          show: false,
          type: process.platform === "darwin" ? "panel" : "toolbar",
          frame: false,
          transparent: true,
          enableLargerThanScreen: true,
          hasShadow: false,
          resizable: false,
          movable: false,
          minimizable: false,
          maximizable: false,
          fullscreenable: false,
          skipTaskbar: true,
          focusable: true,
          webPreferences: { nodeIntegration: false, contextIsolation: true, sandbox: true },
        });
        activeOverlay = overlay;
        overlay.setContentProtection(true);
        overlay.setAlwaysOnTop(true, "screen-saver");
        overlay.setVisibleOnAllWorkspaces(true, {
          visibleOnFullScreen: true,
          skipTransformProcessType: true,
        });
        overlay.webContents.on("page-title-updated", (event, title) => {
          event.preventDefault();
          const signal = parsePickerTitle(title);
          if (!signal) return;
          if (signal.kind === "cancel") finish(null);
          else finish(resolvePickedRect(signal.rect, display.bounds));
        });
        overlay.on("closed", () => finish(null));
        overlay.once("ready-to-show", () => {
          if (!overlay.isDestroyed()) {
            overlay.show();
            overlay.focus();
          }
        });
        void overlay.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(PICKER_PAGE)}`);
      });

      if (!selected) return null;
      const cropped = cropCapturedScreen(source.thumbnail, selected, display.bounds);
      if (!cropped) return null;
      const globalBounds: Bounds = {
        x: display.bounds.x + selected.x,
        y: display.bounds.y + selected.y,
        width: selected.width,
        height: selected.height,
      };
      return {
        image: cropped.image,
        thumbnail: cropped.thumbnail,
        bounds: globalBounds,
        label: pickerLabel(appName, selected),
        app: appName,
      };
    },
  };
}
