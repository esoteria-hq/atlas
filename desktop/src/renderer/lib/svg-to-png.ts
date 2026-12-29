// Pure SVG-to-PNG serialization, rasterization, clipboard image copy, and download helpers.
import { attempt } from "./attempt";

const DEFAULT_WIDTH = 480;
const DEFAULT_HEIGHT = 300;
const DEFAULT_SCALE = 2;
const LIGHT_BACKGROUND = "#ffffff";
const DARK_BACKGROUND = "#121117";
const OBSIDIAN_BACKGROUND = "#0d0d0f";

const CSS_VAR_PATTERN = /var\(\s*(--[a-zA-Z0-9-]+)(?:\s*,\s*([^)]+))?\s*\)/g;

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
  if (!rendered) throw new Error("Could not rasterize SVG to PNG.");
  return rendered;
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
