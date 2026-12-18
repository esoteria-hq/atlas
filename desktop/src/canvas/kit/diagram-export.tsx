// Standalone Canvas-safe SVG-to-PNG export frame (right-click menu, zero renderer imports).
import {
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from "react";
import { type CanvasTheme, useCanvasTheme } from "./theme";

const CANVAS_HEX_COLOR = /^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/;
const CANVAS_CSS_VAR = /var\(\s*(--[a-zA-Z0-9-]+)(?:\s*,\s*([^)]+))?\s*\)/g;

function canvasThemeVars(theme: CanvasTheme): Record<string, string> {
  return {
    "--ac-bg": theme.bg.base,
    "--ac-bg-subtle": theme.bg.subtle,
    "--ac-bg-elevated": theme.bg.elevated,
    "--ac-text": theme.text.primary,
    "--ac-text-2": theme.text.secondary,
    "--ac-text-3": theme.text.tertiary,
    "--ac-line": theme.border.default,
    "--ac-line-soft": theme.border.subtle,
    "--ac-line-strong": theme.border.strong,
    "--ac-font": theme.font.family,
    "--ac-mono": theme.font.mono,
  };
}

function inlineCanvasSvg(
  svg: SVGSVGElement,
  theme: CanvasTheme,
): { xml: string; width: number; height: number } {
  const vb = svg.getAttribute("viewBox");
  let minX = 0;
  let minY = 0;
  let width = 400;
  let height = 280;
  if (vb) {
    const parts = vb
      .trim()
      .split(/[\s,]+/)
      .map(Number);
    if (
      parts.length === 4 &&
      parts.every(Number.isFinite) &&
      (parts[2] ?? 0) > 0 &&
      (parts[3] ?? 0) > 0
    ) {
      minX = parts[0] ?? 0;
      minY = parts[1] ?? 0;
      width = parts[2] ?? 400;
      height = parts[3] ?? 280;
    }
  }

  const clonedNode = svg.cloneNode(true);
  if (!(clonedNode instanceof Element)) {
    const rawXml =
      typeof XMLSerializer !== "undefined"
        ? new XMLSerializer().serializeToString(svg)
        : svg.outerHTML;
    return { xml: rawXml, width, height };
  }
  const clone = clonedNode;
  const vars = canvasThemeVars(theme);
  const resolveVars = (raw: string) =>
    raw.includes("var(")
      ? raw.replace(
          CANVAS_CSS_VAR,
          (match, name: string, fallback?: string) => vars[name] ?? fallback?.trim() ?? match,
        )
      : raw;

  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  clone.setAttribute("xmlns:xlink", "http://www.w3.org/1999/xlink");
  clone.setAttribute("width", String(Math.ceil(width)));
  clone.setAttribute("height", String(Math.ceil(height)));

  for (const el of [clone, ...Array.from(clone.querySelectorAll("*"))]) {
    for (const attr of Array.from(el.attributes)) {
      if (attr.value.includes("var(")) el.setAttribute(attr.name, resolveVars(attr.value));
    }
  }

  // Embed essential Canvas diagram rules so standalone exported SVGs keep crisp node/edge styles.
  const styleEl = svg.ownerDocument.createElementNS("http://www.w3.org/2000/svg", "style");
  styleEl.textContent = [
    `text { fill: ${theme.text.tertiary}; font-size: 11px; font-family: ${theme.font.family}; }`,
    `.ac-value { fill: ${theme.text.primary}; }`,
    `.ac-axis { stroke: ${theme.border.default}; }`,
    `.ac-node rect, .ac-node polygon, .ac-node circle { fill: ${theme.bg.base}; stroke: ${theme.border.strong}; }`,
    `.ac-node text { fill: ${theme.text.primary}; font-size: 12px; }`,
    `.ac-node .ac-node-detail { fill: ${theme.text.tertiary}; font-size: 11px; }`,
    `.ac-edge { stroke: ${theme.border.strong}; fill: none; }`,
    `.ac-venn text { fill: ${theme.text.primary}; font-size: 12px; }`,
  ].join("\n");
  clone.prepend(styleEl);

  const bgRect = svg.ownerDocument.createElementNS("http://www.w3.org/2000/svg", "rect");
  bgRect.setAttribute("x", String(minX));
  bgRect.setAttribute("y", String(minY));
  bgRect.setAttribute("width", String(width));
  bgRect.setAttribute("height", String(height));
  bgRect.setAttribute("fill", theme.bg.base);
  clone.prepend(bgRect);

  const xml =
    typeof XMLSerializer !== "undefined"
      ? new XMLSerializer().serializeToString(clone)
      : clone.outerHTML;
  return { xml, width, height };
}

function canvasCrc32(bytes: Uint8Array): number {
  let crc = 0xffffffff;
  for (const byte of bytes) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit += 1) crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function canvasAdler32(bytes: Uint8Array): number {
  let s1 = 1;
  let s2 = 0;
  for (const byte of bytes) {
    s1 = (s1 + byte) % 65521;
    s2 = (s2 + s1) % 65521;
  }
  return ((s2 << 16) | s1) >>> 0;
}

function canvasPngChunk(type: string, data: Uint8Array): Uint8Array<ArrayBuffer> {
  const chunk = new Uint8Array(12 + data.length);
  const view = new DataView(chunk.buffer);
  view.setUint32(0, data.length);
  for (let i = 0; i < 4; i += 1) chunk[4 + i] = type.charCodeAt(i);
  chunk.set(data, 8);
  view.setUint32(8 + data.length, canvasCrc32(chunk.subarray(4, 8 + data.length)));
  return chunk;
}

function canvasFallbackPng(background: string): Uint8Array<ArrayBuffer> {
  const hexMatch = CANVAS_HEX_COLOR.exec(background.trim());
  const raw = hexMatch?.[1] ?? "ffffff";
  const full = raw.length === 3 ? `${raw[0]}${raw[0]}${raw[1]}${raw[1]}${raw[2]}${raw[2]}` : raw;
  const r = Number.parseInt(full.slice(0, 2), 16);
  const g = Number.parseInt(full.slice(2, 4), 16);
  const b = Number.parseInt(full.slice(4, 6), 16);

  const signature = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  const ihdr = new Uint8Array(13);
  const ihdrView = new DataView(ihdr.buffer);
  ihdrView.setUint32(0, 1);
  ihdrView.setUint32(4, 1);
  ihdr[8] = 8;
  ihdr[9] = 2;

  const scanline = new Uint8Array([0, r, g, b]);
  const zlib = new Uint8Array(2 + 5 + scanline.length + 4);
  zlib[0] = 0x78;
  zlib[1] = 0x01;
  zlib[2] = 0x01;
  zlib[3] = scanline.length;
  zlib[5] = ~scanline.length & 0xff;
  zlib[6] = 0xff;
  zlib.set(scanline, 7);
  new DataView(zlib.buffer).setUint32(7 + scanline.length, canvasAdler32(scanline));

  const parts = [
    signature,
    canvasPngChunk("IHDR", ihdr),
    canvasPngChunk("IDAT", zlib),
    canvasPngChunk("IEND", new Uint8Array(0)),
  ];
  const out = new Uint8Array(parts.reduce((sum, p) => sum + p.length, 0));
  let offset = 0;
  for (const part of parts) {
    out.set(part, offset);
    offset += part.length;
  }
  return out;
}

function getCanvasContext2d(canvas: HTMLCanvasElement): CanvasRenderingContext2D | null {
  try {
    return canvas.getContext("2d");
  } catch {
    return null;
  }
}

function canvasToPngBlob(canvas: HTMLCanvasElement): Promise<Blob | null> {
  if (typeof canvas.toBlob !== "function") return Promise.resolve(null);
  return new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
}

async function loadSvgImage(svgXml: string): Promise<HTMLImageElement | null> {
  const svgBlob = new Blob([svgXml], { type: "image/svg+xml;charset=utf-8" });
  const url = URL.createObjectURL(svgBlob);
  try {
    return await new Promise<HTMLImageElement | null>((resolve) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null);
      img.src = url;
    });
  } finally {
    if (typeof URL.revokeObjectURL === "function") URL.revokeObjectURL(url);
  }
}

async function renderCanvasSvgPngBlob(svg: SVGSVGElement, theme: CanvasTheme): Promise<Blob> {
  const { xml, width, height } = inlineCanvasSvg(svg, theme);
  const scale = 2;

  if (
    typeof document !== "undefined" &&
    typeof Image !== "undefined" &&
    typeof URL !== "undefined" &&
    typeof URL.createObjectURL === "function"
  ) {
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    const ctx = getCanvasContext2d(canvas);
    const image = ctx ? await loadSvgImage(xml) : null;
    if (ctx && image) {
      ctx.fillStyle = theme.bg.base;
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.scale(scale, scale);
      ctx.drawImage(image, 0, 0, width, height);
      const blob = await canvasToPngBlob(canvas);
      if (blob) return blob;
    }
  }

  return new Blob([canvasFallbackPng(theme.bg.base)], { type: "image/png" });
}

export function DiagramExportFrame({
  filename,
  children,
}: {
  filename: string;
  children: ReactNode;
}): ReactNode {
  const theme = useCanvasTheme();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null);

  useEffect(() => {
    if (!menu) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMenu(null);
    };
    const onMouseDown = (event: MouseEvent) => {
      if (
        menuRef.current &&
        event.target instanceof Node &&
        menuRef.current.contains(event.target)
      ) {
        return;
      }
      setMenu(null);
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onMouseDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onMouseDown);
    };
  }, [menu]);

  const onContextMenu = (event: ReactMouseEvent<HTMLDivElement>) => {
    event.preventDefault();
    setMenu({ x: event.clientX, y: event.clientY });
  };

  const copyPng = () => {
    setMenu(null);
    const svg = containerRef.current?.querySelector("svg");
    if (
      !svg ||
      typeof ClipboardItem === "undefined" ||
      typeof navigator === "undefined" ||
      typeof navigator.clipboard?.write !== "function"
    ) {
      return;
    }
    void renderCanvasSvgPngBlob(svg, theme).then(
      (blob) => {
        const item = new ClipboardItem({ "image/png": blob });
        return navigator.clipboard.write([item]).catch(() => undefined);
      },
      () => undefined,
    );
  };

  const downloadPng = () => {
    setMenu(null);
    const svg = containerRef.current?.querySelector("svg");
    if (!svg || typeof URL === "undefined" || typeof URL.createObjectURL !== "function") return;
    void renderCanvasSvgPngBlob(svg, theme).then(
      (blob) => {
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = filename;
        anchor.style.display = "none";
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
        if (typeof URL.revokeObjectURL === "function") URL.revokeObjectURL(url);
      },
      () => undefined,
    );
  };

  const itemStyle = {
    display: "flex",
    alignItems: "center",
    width: "100%",
    height: 32,
    padding: "0 10px",
    border: 0,
    borderRadius: 6,
    background: "transparent",
    color: theme.text.primary,
    fontFamily: theme.font.family,
    fontSize: 13,
    textAlign: "left" as const,
    cursor: "pointer",
  };

  return (
    <div ref={containerRef} style={{ position: "relative" }} onContextMenu={onContextMenu}>
      {children}
      {menu ? (
        <div
          ref={menuRef}
          role="menu"
          aria-label="Diagram actions"
          style={{
            position: "fixed",
            left: menu.x,
            top: menu.y,
            zIndex: 60,
            minWidth: 176,
            padding: 4,
            borderRadius: 10,
            border: `1px solid ${theme.border.default}`,
            background: theme.bg.elevated,
            boxShadow:
              theme.kind === "dark"
                ? "0 16px 40px -16px rgba(0, 0, 0, 0.8)"
                : "0 16px 40px -16px rgba(18, 17, 23, 0.28)",
            display: "flex",
            flexDirection: "column",
            userSelect: "none",
          }}
        >
          <button type="button" role="menuitem" style={itemStyle} onClick={copyPng}>
            Copy image (PNG)
          </button>
          <button type="button" role="menuitem" style={itemStyle} onClick={downloadPng}>
            Download PNG
          </button>
        </div>
      ) : null}
    </div>
  );
}
