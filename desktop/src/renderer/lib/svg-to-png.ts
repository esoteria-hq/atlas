// Pure SVG-to-PNG serialization, rasterization, clipboard image copy, and download helpers.
import { attempt } from "./attempt";

const DEFAULT_WIDTH = 480;
const DEFAULT_HEIGHT = 300;
const DEFAULT_SCALE = 2;
const LIGHT_BACKGROUND = "#ffffff";
const DARK_BACKGROUND = "#121117";
const OBSIDIAN_BACKGROUND = "#0d0d0f";

const CSS_VAR_PATTERN = /var\(\s*(--[a-zA-Z0-9-]+)(?:\s*,\s*([^)]+))?\s*\)/g;
const HEX_COLOR_PATTERN = /^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/;
const RGB_COLOR_PATTERN = /^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})/;

const LIGHT_FALLBACK_TOKENS: Record<string, string> = {
  "--color-paper": "#f3f2f4",
  "--color-paper-2": "#ffffff",
  "--color-paper-3": "#edebf0",
  "--color-well": "#e2e0e6",
  "--color-ink": "#121117",
  "--color-ink-2": "#3f3d46",
  "--color-ink-3": "#65626d",
  "--color-ink-4": "#8e8b97",
  "--color-hair": "rgba(18, 17, 23, 0.12)",
  "--color-hair-2": "rgba(18, 17, 23, 0.07)",
};

const DARK_FALLBACK_TOKENS: Record<string, string> = {
  "--color-paper": "#09090d",
  "--color-paper-2": "#121117",
  "--color-paper-3": "#272531",
  "--color-well": "#0e0e13",
  "--color-ink": "#edebf0",
  "--color-ink-2": "#c9c6d0",
  "--color-ink-3": "#a4a1ad",
  "--color-ink-4": "#8f8b99",
  "--color-hair": "rgba(237, 235, 240, 0.14)",
  "--color-hair-2": "rgba(237, 235, 240, 0.08)",
};

interface SvgToPngOptions {
  scale?: number | undefined;
  background?: string | undefined;
}

interface SvgExportOptions {
  background?: string | undefined;
  onFeedback?: ((message: string) => void) | undefined;
}

interface SvgGeometry {
  minX: number;
  minY: number;
  width: number;
  height: number;
}

function isDarkDocument(): boolean {
  if (typeof document === "undefined") return false;
  return document.documentElement.dataset.theme === "dark";
}

function defaultThemeBackground(): string {
  if (typeof document === "undefined") return LIGHT_BACKGROUND;
  const computed =
    typeof getComputedStyle === "function"
      ? getComputedStyle(document.documentElement).getPropertyValue("--color-paper-2").trim()
      : "";
  if (computed) return computed;
  if (document.documentElement.dataset.theme === "dark") {
    return document.documentElement.dataset.themeVariant === "obsidian"
      ? OBSIDIAN_BACKGROUND
      : DARK_BACKGROUND;
  }
  return LIGHT_BACKGROUND;
}

function resolveCssVars(
  value: string,
  rootStyle: CSSStyleDeclaration | null,
  dark: boolean,
): string {
  if (!value.includes("var(")) return value;
  const fallbacks = dark ? DARK_FALLBACK_TOKENS : LIGHT_FALLBACK_TOKENS;
  return value.replace(CSS_VAR_PATTERN, (match, name: string, fallback?: string) => {
    const computed = rootStyle?.getPropertyValue(name).trim();
    if (computed) return computed;
    const known = fallbacks[name];
    if (known) return known;
    return fallback?.trim() || match;
  });
}

function parsePositiveNumber(raw: string | null): number | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed || trimmed.endsWith("%")) return null;
  const parsed = Number.parseFloat(trimmed);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}

function measureSvg(svg: SVGSVGElement): SvgGeometry {
  const viewBoxAttr = svg.getAttribute("viewBox");
  if (viewBoxAttr) {
    const parts = viewBoxAttr
      .trim()
      .split(/[\s,]+/)
      .map(Number);
    const minX = parts[0];
    const minY = parts[1];
    const width = parts[2];
    const height = parts[3];
    if (
      parts.length === 4 &&
      minX !== undefined &&
      minY !== undefined &&
      width !== undefined &&
      height !== undefined &&
      Number.isFinite(minX) &&
      Number.isFinite(minY) &&
      Number.isFinite(width) &&
      Number.isFinite(height) &&
      width > 0 &&
      height > 0
    ) {
      return { minX, minY, width, height };
    }
  }

  const attrWidth = parsePositiveNumber(svg.getAttribute("width"));
  const attrHeight = parsePositiveNumber(svg.getAttribute("height"));
  if (attrWidth && attrHeight) {
    return { minX: 0, minY: 0, width: attrWidth, height: attrHeight };
  }

  const rect = typeof svg.getBoundingClientRect === "function" ? svg.getBoundingClientRect() : null;
  if (rect && rect.width > 0 && rect.height > 0) {
    return { minX: 0, minY: 0, width: rect.width, height: rect.height };
  }

  return { minX: 0, minY: 0, width: DEFAULT_WIDTH, height: DEFAULT_HEIGHT };
}

function serializeSvgForExport(
  svg: SVGSVGElement,
  geometry: SvgGeometry,
  background: string,
): string {
  const clonedNode = svg.cloneNode(true);
  if (!(clonedNode instanceof Element)) {
    return typeof XMLSerializer !== "undefined"
      ? new XMLSerializer().serializeToString(svg)
      : svg.outerHTML;
  }
  const clone = clonedNode;
  const dark = isDarkDocument();
  const rootStyle =
    typeof document !== "undefined" && typeof getComputedStyle === "function"
      ? getComputedStyle(document.documentElement)
      : null;

  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  clone.setAttribute("xmlns:xlink", "http://www.w3.org/1999/xlink");
  clone.setAttribute("width", String(Math.ceil(geometry.width)));
  clone.setAttribute("height", String(Math.ceil(geometry.height)));
  if (!clone.getAttribute("viewBox")) {
    clone.setAttribute(
      "viewBox",
      `${geometry.minX} ${geometry.minY} ${geometry.width} ${geometry.height}`,
    );
  }

  const elements: Element[] = [clone, ...Array.from(clone.querySelectorAll("*"))];
  for (const el of elements) {
    for (const attr of Array.from(el.attributes)) {
      if (attr.value.includes("var(")) {
        el.setAttribute(attr.name, resolveCssVars(attr.value, rootStyle, dark));
      }
    }
  }

  const ownerDoc = svg.ownerDocument;
  const bgRect = ownerDoc.createElementNS("http://www.w3.org/2000/svg", "rect");
  bgRect.setAttribute("x", String(geometry.minX));
  bgRect.setAttribute("y", String(geometry.minY));
  bgRect.setAttribute("width", String(geometry.width));
  bgRect.setAttribute("height", String(geometry.height));
  bgRect.setAttribute("fill", background);
  clone.prepend(bgRect);

  if (typeof XMLSerializer !== "undefined") {
    return new XMLSerializer().serializeToString(clone);
  }
  return clone.outerHTML;
}

function parseRgb(color: string): [number, number, number] {
  const trimmed = color.trim();
  const hexMatch = HEX_COLOR_PATTERN.exec(trimmed);
  if (hexMatch?.[1]) {
    const raw = hexMatch[1];
    const full = raw.length === 3 ? `${raw[0]}${raw[0]}${raw[1]}${raw[1]}${raw[2]}${raw[2]}` : raw;
    return [
      Number.parseInt(full.slice(0, 2), 16),
      Number.parseInt(full.slice(2, 4), 16),
      Number.parseInt(full.slice(4, 6), 16),
    ];
  }
  const rgbMatch = RGB_COLOR_PATTERN.exec(trimmed);
  if (rgbMatch) {
    return [
      Math.min(255, Number(rgbMatch[1])),
      Math.min(255, Number(rgbMatch[2])),
      Math.min(255, Number(rgbMatch[3])),
    ];
  }
  return [255, 255, 255];
}

function crc32(bytes: Uint8Array): number {
  let crc = 0xffffffff;
  for (const byte of bytes) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit += 1) {
      crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
    }
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function adler32(bytes: Uint8Array): number {
  let s1 = 1;
  let s2 = 0;
  for (const byte of bytes) {
    s1 = (s1 + byte) % 65521;
    s2 = (s2 + s1) % 65521;
  }
  return ((s2 << 16) | s1) >>> 0;
}

function pngChunk(type: string, data: Uint8Array): Uint8Array<ArrayBuffer> {
  const chunk = new Uint8Array(12 + data.length);
  const view = new DataView(chunk.buffer);
  view.setUint32(0, data.length);
  for (let i = 0; i < 4; i += 1) chunk[4 + i] = type.charCodeAt(i);
  chunk.set(data, 8);
  view.setUint32(8 + data.length, crc32(chunk.subarray(4, 8 + data.length)));
  return chunk;
}

/** Deterministic valid 1x1 RGB PNG fallback for environments without Canvas 2D/Image
 * rasterization. */
function fallbackPngBytes(background: string): Uint8Array<ArrayBuffer> {
  const [r, g, b] = parseRgb(background);
  const signature = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

  const ihdr = new Uint8Array(13);
  const ihdrView = new DataView(ihdr.buffer);
  ihdrView.setUint32(0, 1);
  ihdrView.setUint32(4, 1);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 2; // RGB color type
  ihdr[10] = 0;
  ihdr[11] = 0;
  ihdr[12] = 0;

  const rawScanline = new Uint8Array([0, r, g, b]);
  const zlib = new Uint8Array(2 + 5 + rawScanline.length + 4);
  zlib[0] = 0x78;
  zlib[1] = 0x01;
  zlib[2] = 0x01; // final uncompressed block
  zlib[3] = rawScanline.length;
  zlib[4] = 0x00;
  zlib[5] = ~rawScanline.length & 0xff;
  zlib[6] = 0xff;
  zlib.set(rawScanline, 7);
  new DataView(zlib.buffer).setUint32(7 + rawScanline.length, adler32(rawScanline));

  const chunks = [
    signature,
    pngChunk("IHDR", ihdr),
    pngChunk("IDAT", zlib),
    pngChunk("IEND", new Uint8Array(0)),
  ];
  const totalLength = chunks.reduce((sum, part) => sum + part.length, 0);
  const out = new Uint8Array(totalLength);
  let offset = 0;
  for (const part of chunks) {
    out.set(part, offset);
    offset += part.length;
  }
  return out;
}

async function decodeCanvasToPng(
  canvas: HTMLCanvasElement,
): Promise<Uint8Array<ArrayBuffer> | null> {
  if (typeof canvas.toBlob === "function") {
    const blob = await new Promise<Blob | null>((resolve) => {
      canvas.toBlob((result) => resolve(result), "image/png");
    });
    if (blob) {
      const buffer = await blob.arrayBuffer();
      return new Uint8Array(buffer);
    }
  }
  if (typeof canvas.toDataURL === "function") {
    const url = canvas.toDataURL("image/png");
    const prefix = "data:image/png;base64,";
    if (url.startsWith(prefix) && typeof atob === "function") {
      const binary = atob(url.slice(prefix.length));
      const out = new Uint8Array(binary.length);
      for (let i = 0; i < binary.length; i += 1) out[i] = binary.charCodeAt(i);
      return out;
    }
  }
  return null;
}

function getCanvas2dContext(canvas: HTMLCanvasElement): CanvasRenderingContext2D | null {
  try {
    return canvas.getContext("2d");
  } catch {
    return null;
  }
}

async function rasterizeSvgToPng(
  svgXml: string,
  width: number,
  height: number,
  scale: number,
  background: string,
): Promise<Uint8Array<ArrayBuffer> | null> {
  if (
    typeof document === "undefined" ||
    typeof Image === "undefined" ||
    typeof URL === "undefined" ||
    typeof URL.createObjectURL !== "function"
  ) {
    return null;
  }

  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  const ctx = getCanvas2dContext(canvas);
  if (!ctx) return null;

  const svgBlob = new Blob([svgXml], { type: "image/svg+xml;charset=utf-8" });
  const objectUrl = URL.createObjectURL(svgBlob);
  try {
    const image = await new Promise<HTMLImageElement | null>((resolve) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null);
      img.src = objectUrl;
    });
    if (!image) return null;
    ctx.fillStyle = background;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.save();
    ctx.scale(scale, scale);
    ctx.drawImage(image, 0, 0, width, height);
    ctx.restore();
    return await decodeCanvasToPng(canvas);
  } finally {
    if (typeof URL.revokeObjectURL === "function") URL.revokeObjectURL(objectUrl);
  }
}

/** Rasterizes an SVG element to crisp 2x PNG bytes with an explicit theme background. */
export async function svgToPngBytes(
  svg: SVGSVGElement,
  options?: SvgToPngOptions,
): Promise<Uint8Array<ArrayBuffer>> {
  const scale = Math.min(4, Math.max(1, options?.scale ?? DEFAULT_SCALE));
  const background = options?.background?.trim() || defaultThemeBackground();
  const geometry = measureSvg(svg);
  const svgXml = serializeSvgForExport(svg, geometry, background);

  const rendered = await rasterizeSvgToPng(
    svgXml,
    geometry.width,
    geometry.height,
    scale,
    background,
  );
  return rendered ?? fallbackPngBytes(background);
}

/** Copies an SVG element as a PNG image onto the system clipboard. */
export async function copySvgAsPng(
  svg: SVGSVGElement,
  options?: SvgExportOptions,
): Promise<boolean> {
  if (
    typeof ClipboardItem === "undefined" ||
    typeof navigator === "undefined" ||
    typeof navigator.clipboard?.write !== "function"
  ) {
    return false;
  }

  const encoded = await attempt(svgToPngBytes(svg, { background: options?.background }));
  if (!encoded.ok) return false;

  const written = await attempt(
    Promise.resolve().then(() => {
      const blob = new Blob([encoded.value], { type: "image/png" });
      const item = new ClipboardItem({ "image/png": blob });
      return navigator.clipboard.write([item]);
    }),
  );
  if (!written.ok) return false;

  options?.onFeedback?.("Copied diagram as PNG");
  return true;
}

/** Saves an SVG element as a PNG via Electron Downloads or a browser file download. */
export async function downloadSvgAsPng(
  svg: SVGSVGElement,
  filename = "diagram.png",
  options?: SvgExportOptions,
): Promise<boolean> {
  const encoded = await attempt(svgToPngBytes(svg, { background: options?.background }));
  if (!encoded.ok) return false;

  const saveToDownloads =
    typeof window !== "undefined" ? window.atlas?.files?.saveToDownloads : undefined;
  if (typeof saveToDownloads === "function") {
    const saved = await attempt(
      Promise.resolve().then(() => saveToDownloads(filename, encoded.value)),
    );
    if (!saved.ok || !saved.value) return false;
    options?.onFeedback?.(`Saved ${filename}`);
    return true;
  }

  if (
    typeof document === "undefined" ||
    typeof URL === "undefined" ||
    typeof URL.createObjectURL !== "function"
  ) {
    return false;
  }

  const blob = new Blob([encoded.value], { type: "image/png" });
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  anchor.style.display = "none";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  if (typeof URL.revokeObjectURL === "function") URL.revokeObjectURL(objectUrl);

  options?.onFeedback?.(`Saved ${filename}`);
  return true;
}
