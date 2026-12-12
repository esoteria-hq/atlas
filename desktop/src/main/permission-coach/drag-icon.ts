// Builds the native macOS drag-preview badge (`[Atlas icon] [toggle-on]`) passed to
// `webContents.startDrag({ file, icon })`.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { app, nativeImage, type NativeImage } from "electron";

let cached: NativeImage | null = null;

function appIconDataUrl(): string | null {
  const candidates = [
    join(app.getAppPath(), "out", "renderer", "assets", "app-icon.png"),
    join(app.getAppPath(), "src", "renderer", "assets", "brand", "app-icon.png"),
    join(app.getAppPath(), "build", "icon.png"),
  ];
  for (const path of candidates) {
    if (!existsSync(path)) continue;
    try {
      const bytes = readFileSync(path);
      return `data:image/png;base64,${bytes.toString("base64")}`;
    } catch {
      continue;
    }
  }
  return null;
}

/** A compact pill-shaped drag preview showing Atlas's mark beside an enabled macOS-style switch. */
export function dragPreviewIcon(): NativeImage {
  if (cached) return cached;
  const iconHref = appIconDataUrl();
  const iconEl = iconHref
    ? `<image href="${iconHref}" x="10" y="9" width="26" height="26" clip-path="url(#iconClip)"/>`
    : `<rect x="10" y="9" width="26" height="26" rx="6" fill="#18181b"/>`;
  const svg = `
<svg xmlns="http://www.w3.org/2000/svg" width="88" height="44" viewBox="0 0 88 44">
  <defs>
    <clipPath id="iconClip"><rect x="10" y="9" width="26" height="26" rx="6"/></clipPath>
  </defs>
  <rect x="1" y="1" width="86" height="42" rx="14" fill="#1c1c1e" fill-opacity="0.94" stroke="#ffffff" stroke-opacity="0.22" stroke-width="1"/>
  ${iconEl}
  <rect x="44" y="13" width="32" height="18" rx="9" fill="#0a84ff"/>
  <circle cx="67" cy="22" r="7" fill="#ffffff"/>
</svg>`.trim();
  const url = `data:image/svg+xml;base64,${Buffer.from(svg, "utf8").toString("base64")}`;
  cached = nativeImage.createFromDataURL(url);
  return cached;
}
