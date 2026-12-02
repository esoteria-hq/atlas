// A PDF's pages (old Atlas apps/desktop/src/renderer/views/atlas/PdfPages.tsx): each page a canvas
// with its text selectable over it, drawn only near the view and let go when it leaves, at a
// bounded pixel density. Paint and text only: no forms, no scripts, no links that act. A toolbar
// zooms from fitting the width and says which page shows. Loaded lazily, so pdf.js is fetched the
// first time a PDF is opened.
import {
  getDocument,
  GlobalWorkerOptions,
  type PDFDocumentProxy,
  type RenderTask,
  TextLayer,
} from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { useEffect, useRef, useState } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import "./pdf-preview.css";
import { FIT, zoomIn, zoomOut } from "./pdf-zoom";
import { PreviewWaiting } from "./PreviewWaiting";

GlobalWorkerOptions.workerSrc = workerUrl;

const MAX_PAGES = 2000;
/** Widest a page draws, in CSS pixels. */
const MAX_WIDTH = 1000;
/** How far beyond the view a page draws ahead of being scrolled to. */
const NEAR = "600px";

export default function PdfPages({
  pdf: bytes,
  onFailed,
  zoom: zoomKeys = true,
}: {
  pdf: Uint8Array;
  onFailed: () => void;
  /** Zoom out, Fit to width and Zoom in; the chat's preview pane shows the pages without them. */
  zoom?: boolean;
}) {
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [ratio, setRatio] = useState(1 / Math.SQRT2);
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(0);
  const [current, setCurrent] = useState(1);
  const [zoom, setZoom] = useState(FIT);

  useEffect(() => {
    let live = true;
    // pdf.js takes the buffer over, so it gets its own copy and the cached bytes stay whole.
    const task = getDocument({
      data: bytes.slice(),
      enableXfa: false,
      useSystemFonts: true,
      maxImageSize: 16_000_000,
      canvasMaxAreaInBytes: 32_000_000,
    });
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
    const fit = () => setWidth(Math.min(MAX_WIDTH, Math.max(0, root.clientWidth - 32)));
    const sized = new ResizeObserver(fit);
    sized.observe(root);
    fit();
    return () => sized.disconnect();
  }, [root]);

  if (!pdf) return <PreviewWaiting />;
  const drawn = Math.round(width * zoom);
  return (
    <div className="pdf-reader">
      <div className="pdf-toolbar" role="toolbar" aria-label="Pages">
        <span className="pdf-page-indicator" aria-live="polite">
          Page {current} of {pdf.numPages}
        </span>
        {zoomKeys && (
          <span className="ml-auto flex items-center gap-0.5">
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="Zoom out"
              title="Zoom out"
              disabled={zoom === zoomOut(zoom)}
              onClick={() => setZoom(zoomOut(zoom))}
            >
              <Icon name="collapse" size="s" />
            </Button>
            <Button
              variant="ghost"
              size="sm"
              aria-label="Fit to width"
              title="Fit to width"
              onClick={() => setZoom(FIT)}
            >
              {Math.round(zoom * 100)}%
            </Button>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="Zoom in"
              title="Zoom in"
              disabled={zoom === zoomIn(zoom)}
              onClick={() => setZoom(zoomIn(zoom))}
            >
              <Icon name="expand" size="s" />
            </Button>
          </span>
        )}
      </div>
      <div
        ref={setRoot}
        className="pdf-pages-scroll"
        role="region"
        // Keyboard users focus the pages to scroll through them.
        tabIndex={0}
        aria-label="Pages"
      >
        {root &&
          width > 0 &&
          Array.from({ length: pdf.numPages }, (_, i) => i + 1).map((number) => (
            <div
              key={number}
              className="pdf-page-slot"
              style={{ width: drawn, maxWidth: zoom > FIT ? "none" : undefined }}
            >
              <Page
                pdf={pdf}
                number={number}
                width={drawn}
                ratio={ratio}
                root={root}
                onVisible={setCurrent}
              />
            </div>
          ))}
      </div>
    </div>
  );
}

function Page({
  pdf,
  number,
  width,
  ratio,
  root,
  onVisible,
}: {
  pdf: PDFDocumentProxy;
  number: number;
  width: number;
  ratio: number;
  root: HTMLDivElement;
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
      { root, rootMargin: "-10% 0px -60% 0px" },
    );
    nearby.observe(node);
    showing.observe(node);
    return () => {
      nearby.disconnect();
      showing.disconnect();
    };
  }, [root, number, onVisible]);

  useEffect(() => {
    const node = host.current;
    if (!node || !near || width < 1) return;
    let live = true;
    let render: RenderTask | undefined;
    let text: TextLayer | undefined;
    const canvas = document.createElement("canvas");
    canvas.setAttribute("aria-hidden", "true");
    const layer = document.createElement("div");
    layer.className = "pdf-text-layer";
    node.replaceChildren(canvas, layer);
    void (async () => {
      const page = await pdf.getPage(number);
      if (!live) return;
      const base = page.getViewport({ scale: 1 });
      const viewport = page.getViewport({ scale: width / base.width });
      setAspect(base.width / base.height);
      // Bound the pixels a page holds; a page far from view lets its canvas go.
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
    })().catch(() => {
      if (live) setFailed(true);
    });
    return () => {
      live = false;
      render?.cancel();
      text?.cancel();
      node.replaceChildren();
      canvas.width = 0;
      canvas.height = 0;
    };
  }, [pdf, number, width, near]);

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
