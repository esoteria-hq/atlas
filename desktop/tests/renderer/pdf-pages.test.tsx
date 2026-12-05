// A PDF draws as paint and text: pdf.js runs none of its forms or scripts and none of its links act.
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

const MODES = { DISABLE: 0, ENABLE: 1, ENABLE_FORMS: 2, ENABLE_STORAGE: 3 };
const opened: Record<string, unknown>[] = [];
const drawn: Record<string, unknown>[] = [];

vi.mock("pdfjs-dist/build/pdf.worker.min.mjs?url", () => ({ default: "pdf.worker.js" }));
vi.mock("pdfjs-dist", () => {
  const page = {
    userUnit: 1,
    getViewport: ({ scale }: { scale: number }) => ({
      width: 600 * scale,
      height: 800 * scale,
      scale,
    }),
    render: (options: Record<string, unknown>) => {
      drawn.push(options);
      return { promise: Promise.resolve(), cancel: () => undefined };
    },
    getTextContent: async () => ({ items: [], styles: {} }),
  };
  return {
    AnnotationMode: MODES,
    GlobalWorkerOptions: {},
    getDocument: (options: Record<string, unknown>) => {
      opened.push(options);
      return {
        promise: Promise.resolve({ numPages: 1, getPage: async () => page }),
        destroy: async () => undefined,
      };
    },
    TextLayer: class {
      render = async () => undefined;
      cancel = () => undefined;
    },
  };
});

const { default: PdfPages } = await import("../../src/renderer/app/files/PdfPages");

afterEach(() => {
  vi.restoreAllMocks();
  opened.length = 0;
  drawn.length = 0;
});

it("opens with no forms, draws each page's annotations as paint only, and adds nothing that acts", async () => {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(632);

  render(<PdfPages pdf={new Uint8Array([37, 80, 68, 70])} onFailed={() => undefined} />);

  await waitFor(() => expect(drawn).toHaveLength(1));
  expect(opened).toEqual([expect.objectContaining({ enableXfa: false })]);
  expect(drawn[0]?.["annotationMode"] ?? MODES.ENABLE).toBe(MODES.ENABLE);
  const pages = screen.getByRole("region", { name: "Pages" });
  expect(pages.querySelectorAll("a, input, select, textarea, button, iframe, form")).toHaveLength(
    0,
  );
});
