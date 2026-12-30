// A PDF's pages: canvas, selectable text, and safe clickable links, drawn only near the view.
import {
  AnnotationMode,
  type PageViewport,
  type PDFDocumentProxy,
  type RenderTask,
  TextLayer,
} from "pdfjs-dist";
import { useEffect, useRef, useState } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import "./pdf-preview.css";
import { startPdf } from "./pdf-doc";
import { FIT, zoomIn, zoomOut } from "./pdf-zoom";
import { PreviewWaiting } from "./PreviewWaiting";

const MAX_PAGES = 2000;
const MAX_WIDTH = 1000;
const NEAR = "600px";

type PdfPageRef = Parameters<PDFDocumentProxy["getPageIndex"]>[0];

type LinkAnnotation = {
  subtype?: unknown;
  rect?: unknown;
  url?: unknown;
  dest?: unknown;
  overlaidText?: unknown;
};

type LinkBox = {
  leftPct: number;
  topPct: number;
  widthPct: number;
  heightPct: number;
};

/** Accepts only http: and https: URLs from PDF annotations; rejects all other schemes. */
export function safePdfUrl(raw: unknown): string | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    return parsed.href;
  } catch {
    return null;
  }
}

function isPdfPageRef(value: unknown): value is PdfPageRef {
  return (
    typeof value === "object" &&
    value !== null &&
    "num" in value &&
    "gen" in value &&
    typeof value.num === "number" &&
    typeof value.gen === "number"
  );
}

function viewportRectOf(
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  viewport: PageViewport,
): [number, number, number, number] {
  if (typeof viewport.convertToViewportPoint === "function") {
    const p1 = viewport.convertToViewportPoint(x1, y1);
    const p2 = viewport.convertToViewportPoint(x2, y2);
    const vx1 = Number(p1[0]);
    const vy1 = Number(p1[1]);
    const vx2 = Number(p2[0]);
    const vy2 = Number(p2[1]);
    return [Math.min(vx1, vx2), Math.max(vx1, vx2), Math.min(vy1, vy2), Math.max(vy1, vy2)];
  }
  return [
    Math.min(x1, x2) * viewport.scale,
    Math.max(x1, x2) * viewport.scale,
    viewport.height - Math.max(y1, y2) * viewport.scale,
    viewport.height - Math.min(y1, y2) * viewport.scale,
  ];
}

function finiteCoord(coords: readonly unknown[], index: number): number | null {
  const value = coords[index];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function annotationBox(rect: unknown, viewport: PageViewport): LinkBox | null {
  if (!Array.isArray(rect) || rect.length !== 4) return null;
  const x1 = finiteCoord(rect, 0);
  const y1 = finiteCoord(rect, 1);
  const x2 = finiteCoord(rect, 2);
  const y2 = finiteCoord(rect, 3);
  if (x1 === null || y1 === null || x2 === null || y2 === null) return null;
  if (viewport.width <= 0 || viewport.height <= 0) return null;
  const [left, right, top, bottom] = viewportRectOf(x1, y1, x2, y2, viewport);
  const widthPct = ((right - left) / viewport.width) * 100;
  const heightPct = ((bottom - top) / viewport.height) * 100;
  if (widthPct <= 0 || heightPct <= 0) return null;
  return {
    leftPct: (left / viewport.width) * 100,
    topPct: (top / viewport.height) * 100,
    widthPct,
    heightPct,
  };
}

/** Resolves a PDF link destination (named string or explicit array) to a 1-based page number. */
async function resolveDestinationPage(
  pdf: PDFDocumentProxy,
  dest: unknown,
): Promise<number | null> {
  try {
    const explicit =
      typeof dest === "string" ? await pdf.getDestination(dest) : Array.isArray(dest) ? dest : null;
    if (!Array.isArray(explicit) || explicit.length === 0) return null;
    const target: unknown = explicit[0];
    let pageNumber: number | null = null;
    if (typeof target === "number" && Number.isFinite(target)) {
      pageNumber = Math.floor(target) + 1;
    } else if (isPdfPageRef(target)) {
      pageNumber = (await pdf.getPageIndex(target)) + 1;
    }
    return pageNumber !== null && pageNumber >= 1 && pageNumber <= pdf.numPages ? pageNumber : null;
  } catch {
    return null;
  }
}

function positionLink(anchor: HTMLAnchorElement, box: LinkBox): void {
  anchor.className = "pdf-link";
  anchor.style.left = `${box.leftPct}%`;
  anchor.style.top = `${box.topPct}%`;
  anchor.style.width = `${box.widthPct}%`;
  anchor.style.height = `${box.heightPct}%`;
}

function buildLinkElement(
  ann: LinkAnnotation,
  viewport: PageViewport,
  pdf: PDFDocumentProxy,
  onJump: (pageNumber: number) => void,
): HTMLAnchorElement | null {
  if (ann.subtype !== "Link") return null;
  const box = annotationBox(ann.rect, viewport);
  if (!box) return null;
  const labelText = typeof ann.overlaidText === "string" ? ann.overlaidText.trim() : "";

  if (ann.url !== undefined && ann.url !== null) {
    const safeUrl = safePdfUrl(ann.url);
    if (!safeUrl) return null;
    const anchor = document.createElement("a");
    positionLink(anchor, box);
    anchor.href = safeUrl;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    anchor.title = safeUrl;
    anchor.setAttribute("aria-label", labelText || safeUrl);
    return anchor;
  }

  if (ann.dest !== undefined && ann.dest !== null) {
    const anchor = document.createElement("a");
    positionLink(anchor, box);
    anchor.href = "#";
    anchor.setAttribute("aria-label", labelText || "Jump to section");
    anchor.addEventListener("click", (event) => {
      event.preventDefault();
      void resolveDestinationPage(pdf, ann.dest).then((targetPage) => {
        if (targetPage !== null) onJump(targetPage);
      });
    });
    return anchor;
  }

  return null;
}

function renderLinkAnnotations(
  rawAnnotations: unknown[],
  linksLayer: HTMLDivElement,
  viewport: PageViewport,
  pdf: PDFDocumentProxy,
  onJump: (pageNumber: number) => void,
): void {
  const fragment = document.createDocumentFragment();
  for (const raw of rawAnnotations) {
    if (!raw || typeof raw !== "object") continue;
    const anchor = buildLinkElement(raw, viewport, pdf, onJump);
    if (anchor) fragment.append(anchor);
  }
  linksLayer.replaceChildren(fragment);
}

function PdfToolbar({
  current,
  total,
  zoom,
  zoomKeys,
  onZoom,
  onGo,
}: {
  current: number;
  total: number;
  zoom: number;
  zoomKeys: boolean;
  onZoom: (next: number) => void;
  /** Slides have keys to go along them; pages are scrolled. */
  onGo?: ((number: number) => void) | undefined;
}) {
  return (
    <div className="pdf-toolbar" role="toolbar" aria-label="Pages">
      <span className="pdf-page-indicator" aria-live="polite">
        {onGo ? "Slide" : "Page"} {current} of {total}
      </span>
      {onGo && total > 1 && (
        <span className="flex items-center gap-0.5">
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Previous slide"
            disabled={current === 1}
            onClick={() => onGo(current - 1)}
          >
            <Icon name="left" size="s" />
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Next slide"
            disabled={current === total}
            onClick={() => onGo(current + 1)}
          >
            <Icon name="right" size="s" />
          </Button>
        </span>
      )}
      {zoomKeys && (
        <span className="ml-auto flex items-center gap-0.5">
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Zoom out"
            title="Zoom out"
            disabled={zoom === zoomOut(zoom)}
            onClick={() => onZoom(zoomOut(zoom))}
          >
            <Icon name="collapse" size="s" />
          </Button>
          <Button
            variant="ghost"
            size="sm"
            aria-label="Fit to width"
            title="Fit to width"
            onClick={() => onZoom(FIT)}
          >
            {Math.round(zoom * 100)}%
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Zoom in"
            title="Zoom in"
            disabled={zoom === zoomIn(zoom)}
            onClick={() => onZoom(zoomIn(zoom))}
          >
            <Icon name="expand" size="s" />
          </Button>
        </span>
      )}
    </div>
  );
}

export default function PdfPages({
  pdf: bytes,
  onFailed,
  zoom: zoomKeys = true,
  sideways = false,
}: {
  pdf: Uint8Array;
  onFailed: () => void;
  zoom?: boolean;
  /** Slides stand side by side, each whole; pages go down. */
  sideways?: boolean;
}) {
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [ratio, setRatio] = useState(1 / Math.SQRT2);
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const [room, setRoom] = useState({ wide: 0, high: 0 });
  const [current, setCurrent] = useState(1);
  const [zoom, setZoom] = useState(FIT);

  useEffect(() => {
    let live = true;
    const task = startPdf(bytes);
    void (async () => {
      const doc = await task.promise;
      if (doc.numPages > MAX_PAGES) throw new Error("Too many pages to preview");
      const first = (await doc.getPage(1)).getViewport({ scale: 1 });
      if (!live) return;
      setRatio(first.width / first.height);
      setPdf(doc);
    })().catch(() => {
      if (live) onFailed();
    });
    return () => {
      live = false;
      void task.destroy();
    };
  }, [bytes, onFailed]);

  useEffect(() => {
    if (!root) return;
    const fit = () => setRoom({ wide: root.clientWidth, high: root.clientHeight });
    const sized = new ResizeObserver(fit);
    sized.observe(root);
    fit();
    return () => sized.disconnect();
  }, [root]);

  const attach = (node: HTMLDivElement | null) => {
    setRoot(node);
    return node && sideways ? wheelAlong(node) : undefined;
  };

  if (!pdf) return <PreviewWaiting />;
  const across = Math.max(0, room.wide - 32);
  const width = Math.min(
    sideways ? Math.max(0, Math.min(across - 48, (room.high - 56) * ratio)) : MAX_WIDTH,
    across,
  );
  const drawn = Math.round(width * zoom);
  const go = (number: number) => {
    if (root && number >= 1 && number <= pdf.numPages) toSlot(root, number);
  };
  return (
    <div className="pdf-reader">
      <PdfToolbar
        current={current}
        total={pdf.numPages}
        zoom={zoom}
        zoomKeys={zoomKeys}
        onZoom={setZoom}
        onGo={sideways ? go : undefined}
      />
      <div
        ref={attach}
        className="pdf-pages-scroll"
        data-sideways={sideways || undefined}
        role="region"
        tabIndex={0}
        aria-label={sideways ? "Slides" : "Pages"}
        onKeyDown={(event) => {
          const by = { ArrowRight: 1, PageDown: 1, ArrowLeft: -1, PageUp: -1 }[event.key];
          if (!sideways || !by || event.metaKey || event.ctrlKey || event.altKey) return;
          event.preventDefault();
          go(current + by);
        }}
      >
        {root &&
          width > 0 &&
          Array.from({ length: pdf.numPages }, (_, i) => i + 1).map((number) => (
            <div
              key={number}
              data-pdf-page={number}
              className="pdf-page-slot"
              style={{ width: drawn, maxWidth: zoom > FIT ? "none" : undefined }}
            >
              <Page
                pdf={pdf}
                number={number}
                width={drawn}
                ratio={ratio}
                root={root}
                sideways={sideways}
                onVisible={setCurrent}
              />
            </div>
          ))}
      </div>
    </div>
  );
}

/** A wheel goes along slides that stand side by side; fingers going sideways already do. */
function wheelAlong(root: HTMLElement): () => void {
  const along = (event: WheelEvent) => {
    if (event.ctrlKey || Math.abs(event.deltaX) >= Math.abs(event.deltaY)) return;
    if (root.scrollHeight > root.clientHeight + 1) return;
    event.preventDefault();
    root.scrollLeft += event.deltaMode === 1 ? event.deltaY * 32 : event.deltaY;
  };
  root.addEventListener("wheel", along, { passive: false });
  return () => root.removeEventListener("wheel", along);
}

/** Brings page `number` up: to the top, or, side by side, to the middle. */
function toSlot(root: HTMLElement, number: number): void {
  const slot = root.querySelector<HTMLElement>(`[data-pdf-page="${number}"]`);
  const sideways = root.dataset.sideways !== undefined;
  slot?.scrollIntoView?.({
    behavior: prefersReducedMotion() ? "auto" : "smooth",
    ...(sideways ? { block: "nearest", inline: "center" } : { block: "start" }),
  });
}

function paintPdfPage(opts: {
  pdf: PDFDocumentProxy;
  number: number;
  width: number;
  node: HTMLDivElement;
  root: HTMLDivElement;
  onAspect: (ratio: number) => void;
  onVisible: (page: number) => void;
  onFailed: () => void;
}): () => void {
  const { pdf, number, width, node, root, onAspect, onVisible, onFailed } = opts;
  let live = true;
  let render: RenderTask | undefined;
  let text: TextLayer | undefined;
  const canvas = document.createElement("canvas");
  canvas.setAttribute("aria-hidden", "true");
  const layer = document.createElement("div");
  layer.className = "pdf-text-layer";
  const linksLayer = document.createElement("div");
  linksLayer.className = "pdf-link-layer";
  node.replaceChildren(canvas, layer, linksLayer);
  const jumpToPage = (targetPage: number) => {
    toSlot(root, targetPage);
    onVisible(targetPage);
  };
  void (async () => {
    const page = await pdf.getPage(number);
    if (!live) return;
    const base = page.getViewport({ scale: 1 });
    const viewport = page.getViewport({ scale: width / base.width });
    onAspect(base.width / base.height);
    const density = Math.min(
      window.devicePixelRatio || 1,
      2,
      Math.sqrt(8_000_000 / (viewport.width * viewport.height)),
    );
    canvas.width = Math.max(1, Math.floor(viewport.width * density));
    canvas.height = Math.max(1, Math.floor(viewport.height * density));
    node.style.setProperty("--total-scale-factor", String(viewport.scale * page.userUnit));
    render = page.render({
      canvas,
      viewport,
      transform: [density, 0, 0, density, 0, 0],
      background: "white",
      // Form fields stay paint-only; safe link annotations are mounted separately in linksLayer.
      annotationMode: AnnotationMode.ENABLE,
    });
    await render.promise;
    if (!live) return;
    text = new TextLayer({
      textContentSource: await page.getTextContent(),
      container: layer,
      viewport,
    });
    if (!live) return;
    await text.render();
    if (!live) return;
    const rawAnnotations: unknown[] =
      typeof page.getAnnotations === "function" ? await page.getAnnotations() : [];
    if (!live) return;
    renderLinkAnnotations(rawAnnotations, linksLayer, viewport, pdf, jumpToPage);
  })().catch(() => {
    if (live) onFailed();
  });
  return () => {
    live = false;
    render?.cancel();
    text?.cancel();
    node.replaceChildren();
    canvas.width = 0;
    canvas.height = 0;
  };
}

function Page({
  pdf,
  number,
  width,
  ratio,
  root,
  sideways,
  onVisible,
}: {
  pdf: PDFDocumentProxy;
  number: number;
  width: number;
  ratio: number;
  root: HTMLDivElement;
  sideways: boolean;
  onVisible: (page: number) => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(number === 1);
  const [aspect, setAspect] = useState(ratio);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const node = host.current;
    if (!node) return;
    const nearby = new IntersectionObserver(([entry]) => setNear(Boolean(entry?.isIntersecting)), {
      root,
      rootMargin: NEAR,
    });
    const showing = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) onVisible(number);
      },
      { root, rootMargin: sideways ? "0px -49% 0px -49%" : "-10% 0px -60% 0px" },
    );
    nearby.observe(node);
    showing.observe(node);
    return () => {
      nearby.disconnect();
      showing.disconnect();
    };
  }, [root, sideways, number, onVisible]);

  useEffect(() => {
    const node = host.current;
    if (!node || !near || width < 1) return;
    return paintPdfPage({
      pdf,
      number,
      width,
      node,
      root,
      onAspect: setAspect,
      onVisible,
      onFailed: () => setFailed(true),
    });
  }, [pdf, number, width, near, root, onVisible]);

  return (
    <div className="w-full">
      <div
        ref={host}
        className="pdf-page"
        style={{ aspectRatio: aspect }}
        role="region"
        aria-label={`Page ${number}`}
      />
      {failed && (
        <p role="alert" className="m-0 mt-2 text-meta text-ink-2">
          Could not render page {number}. Export the original to read it.
        </p>
      )}
    </div>
  );
}
