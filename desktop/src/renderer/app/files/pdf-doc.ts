// A PDF opened by pdf.js with the limits every preview keeps, and one page of it painted.
import {
  AnnotationMode,
  getDocument,
  GlobalWorkerOptions,
  type PDFDocumentProxy,
  type RenderTask,
} from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";

GlobalWorkerOptions.workerSrc = workerUrl;

/** Starts reading `bytes`; pdf.js takes the buffer over, so it gets its own copy. */
export const startPdf = (bytes: Uint8Array) =>
  getDocument({
    data: bytes.slice(),
    enableXfa: false,
    useSystemFonts: true,
    maxImageSize: 16_000_000,
    canvasMaxAreaInBytes: 32_000_000,
  });

/** Paints page `number` over `canvas` at `width` px, and says its proportions; returns what stops
 * it. */
export function paintPage(
  pdf: PDFDocumentProxy,
  number: number,
  width: number,
  canvas: HTMLCanvasElement,
  on: { painted: (ratio: number) => void; failed: () => void },
): () => void {
  let live = true;
  let render: RenderTask | undefined;
  void (async () => {
    const page = await pdf.getPage(number);
    if (!live) return;
    const density = Math.min(window.devicePixelRatio || 1, 2);
    const own = page.getViewport({ scale: 1 });
    const viewport = page.getViewport({ scale: (width * density) / own.width });
    // Drawn aside and put on whole, so leafing never shows a blank between two pages.
    const aside = document.createElement("canvas");
    aside.width = Math.max(1, Math.floor(viewport.width));
    aside.height = Math.max(1, Math.floor(viewport.height));
    render = page.render({
      canvas: aside,
      viewport,
      background: "white",
      annotationMode: AnnotationMode.ENABLE,
    });
    await render.promise;
    if (!live) return;
    canvas.width = aside.width;
    canvas.height = aside.height;
    canvas.getContext("2d")?.drawImage(aside, 0, 0);
    // The page's own, not the canvas's: whole pixels say a hair more or less at each width.
    on.painted(own.width / own.height);
  })().catch(() => {
    if (live) on.failed();
  });
  return () => {
    live = false;
    render?.cancel();
  };
}
