// Builds a guaranteed non-empty PNG NativeImage for Electron's synchronous `webContents.startDrag`
// on macOS. Electron's `nativeImage.createFromDataURL` only accepts PNG/JPEG (never SVG), and
// `startDrag` must run synchronously inside the dragstart turn while macOS's NSEvent is active.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { app, nativeImage, type NativeImage } from "electron";

const PNG_PREFIX = "data:image/png;base64,";
const PREVIEW_WIDTH = 88;
const PREVIEW_HEIGHT = 44;

let fallbackIcon: NativeImage | null = null;
let lastDataUrl: string | null = null;
let lastDecoded: NativeImage | null = null;

function solidFallbackBitmap(): NativeImage {
  const width = 44;
  const height = 44;
  const buf = Buffer.alloc(width * height * 4);
  for (let i = 0; i < width * height; i++) {
    const off = i * 4;
    buf[off] = 30;
    buf[off + 1] = 28;
    buf[off + 2] = 28;
    buf[off + 3] = 240;
  }
  return nativeImage.createFromBitmap(buf, { width, height, scaleFactor: 1 });
}

function diskFallbackIcon(): NativeImage {
  const candidates = [
    join(app.getAppPath(), "build", "icon.png"),
    join(app.getAppPath(), "src", "renderer", "assets", "brand", "app-icon.png"),
  ];
  for (const path of candidates) {
    if (!existsSync(path)) continue;
    const loaded = nativeImage.createFromPath(path);
    if (!loaded.isEmpty()) return loaded.resize({ width: 44, height: 44 });
  }
  return solidFallbackBitmap();
}

/** Pre-loads macOS's native app bundle icon ahead of time so `dragPreviewIcon()` stays synchronous
 * when the user begins dragging. */
export async function primeDragFallbackIcon(bundlePath: string | null): Promise<void> {
  if (fallbackIcon && !fallbackIcon.isEmpty()) return;
  if (bundlePath && existsSync(bundlePath)) {
    try {
      const icon = await app.getFileIcon(bundlePath, { size: "normal" });
      if (!icon.isEmpty()) {
        fallbackIcon = icon;
        return;
      }
    } catch {
      // Fall through to bundled PNG.
    }
  }
  fallbackIcon = diskFallbackIcon();
}

/** Synchronously returns a non-empty Retina PNG drag preview: uses the renderer's pre-rendered
 * `[Atlas icon] [toggle-on]` pill PNG when provided, falling back to Atlas.app's native icon. */
export function dragPreviewIcon(iconDataUrl?: string): NativeImage {
  if (iconDataUrl && iconDataUrl.startsWith(PNG_PREFIX)) {
    if (iconDataUrl === lastDataUrl && lastDecoded && !lastDecoded.isEmpty()) {
      return lastDecoded;
    }
    try {
      const buffer = Buffer.from(iconDataUrl.slice(PNG_PREFIX.length), "base64");
      const image = nativeImage.createEmpty();
      image.addRepresentation({
        scaleFactor: 2,
        width: PREVIEW_WIDTH,
        height: PREVIEW_HEIGHT,
        buffer,
      });
      if (!image.isEmpty()) {
        lastDataUrl = iconDataUrl;
        lastDecoded = image;
        return image;
      }
    } catch {
      // Fall back to native icon below.
    }
  }
  if (!fallbackIcon || fallbackIcon.isEmpty()) {
    fallbackIcon = diskFallbackIcon();
  }
  return fallbackIcon;
}
