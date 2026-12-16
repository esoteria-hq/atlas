// A PDF draws as paint, selectable text, and safe clickable links; forms and unsafe URLs never act.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

const MODES = { DISABLE: 0, ENABLE: 1, ENABLE_FORMS: 2, ENABLE_STORAGE: 3 };
const opened: Record<string, unknown>[] = [];
const drawn: Record<string, unknown>[] = [];

let mockNumPages = 1;
let mockAnnotations: Record<string, unknown>[] = [];
let mockDestinations: Record<string, unknown[] | null> = {};
let mockPageIndexes = new Map<object, number>();

vi.mock("pdfjs-dist/build/pdf.worker.min.mjs?url", () => ({ default: "pdf.worker.js" }));
vi.mock("pdfjs-dist", () => {
  const page = {
    userUnit: 1,
    getViewport: ({ scale }: { scale: number }) => ({
      width: 600 * scale,
      height: 800 * scale,
      scale,
      convertToViewportPoint: (x: number, y: number) => [x * scale, (800 - y) * scale],
    }),
    render: (options: Record<string, unknown>) => {
      drawn.push(options);
      return { promise: Promise.resolve(), cancel: () => undefined };
    },
    getTextContent: async () => ({ items: [], styles: {} }),
    getAnnotations: async () => mockAnnotations,
  };
  return {
    AnnotationMode: MODES,
    GlobalWorkerOptions: {},
    getDocument: (options: Record<string, unknown>) => {
      opened.push(options);
      return {
        promise: Promise.resolve({
          numPages: mockNumPages,
          getPage: async () => page,
          getDestination: async (name: string) => mockDestinations[name] ?? null,
          getPageIndex: async (ref: object) => {
            const found = mockPageIndexes.get(ref);
            if (found === undefined) throw new Error("Unknown ref");
            return found;
          },
        }),
        destroy: async () => undefined,
      };
    },
    TextLayer: class {
      render = async () => undefined;
      cancel = () => undefined;
    },
  };
});

const { default: PdfPages, safePdfUrl } = await import("../../src/renderer/app/files/PdfPages");

function stubPdfEnvironment() {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(632);
}

afterEach(() => {
  vi.restoreAllMocks();
  opened.length = 0;
  drawn.length = 0;
  mockNumPages = 1;
  mockAnnotations = [];
  mockDestinations = {};
  mockPageIndexes = new Map();
});

it("opens with no forms, draws each page's annotations as paint only, and adds nothing that acts", async () => {
  stubPdfEnvironment();

  render(<PdfPages pdf={new Uint8Array([37, 80, 68, 70])} onFailed={() => undefined} />);

  await waitFor(() => expect(drawn).toHaveLength(1));
  expect(opened).toEqual([expect.objectContaining({ enableXfa: false })]);
  expect(drawn[0]?.["annotationMode"]).toBe(MODES.ENABLE);
  const pages = screen.getByRole("region", { name: "Pages" });
  expect(pages.querySelectorAll("a, input, select, textarea, button, iframe, form")).toHaveLength(
    0,
  );
});

it("allows only http and https external URLs and rejects unsafe schemes", () => {
  expect(safePdfUrl("https://example.com/docs?q=1")).toBe("https://example.com/docs?q=1");
  expect(safePdfUrl("http://example.org/path")).toBe("http://example.org/path");
  expect(safePdfUrl("javascript:alert(1)")).toBeNull();
  expect(safePdfUrl("file:///etc/passwd")).toBeNull();
  expect(safePdfUrl("data:text/html,<script>alert(1)</script>")).toBeNull();
  expect(safePdfUrl("vbscript:msgbox(1)")).toBeNull();
  expect(safePdfUrl("mailto:user@example.com")).toBeNull();
  expect(safePdfUrl("not a url")).toBeNull();
});

it("renders clickable external http/https links and ignores unsafe URLs and form widgets", async () => {
  stubPdfEnvironment();
  mockAnnotations = [
    {
      subtype: "Link",
      rect: [60, 700, 180, 740],
      url: "https://example.com/report",
      overlaidText: "Open report",
    },
    {
      subtype: "Link",
      rect: [60, 640, 180, 680],
      url: "http://example.org/guide",
    },
    {
      subtype: "Link",
      rect: [60, 580, 180, 620],
      url: "javascript:alert(1)",
    },
    {
      subtype: "Link",
      rect: [60, 520, 180, 560],
      url: "file:///etc/passwd",
    },
    {
      subtype: "Link",
      rect: [60, 460, 180, 500],
      url: "data:text/html,hi",
    },
    {
      subtype: "Widget",
      rect: [60, 400, 180, 440],
      fieldType: "Tx",
    },
  ];

  render(<PdfPages pdf={new Uint8Array([37, 80, 68, 70])} onFailed={() => undefined} />);

  const pages = await screen.findByRole("region", { name: "Pages" });
  const reportLink = await within(pages).findByRole("link", { name: "Open report" });
  expect(reportLink).toHaveAttribute("href", "https://example.com/report");
  expect(reportLink).toHaveAttribute("target", "_blank");
  expect(reportLink).toHaveAttribute("rel", "noopener noreferrer");
  expect(reportLink.style.left).toBe("10%");
  expect(reportLink.style.width).toBe("20%");
  expect(reportLink.closest(".pdf-link-layer")).not.toBeNull();

  const httpLink = within(pages).getByRole("link", { name: "http://example.org/guide" });
  expect(httpLink).toHaveAttribute("href", "http://example.org/guide");
  expect(httpLink).toHaveAttribute("target", "_blank");
  expect(httpLink).toHaveAttribute("rel", "noopener noreferrer");

  expect(pages.querySelectorAll("a")).toHaveLength(2);
  expect(pages.querySelectorAll("input, select, textarea, button, iframe, form")).toHaveLength(0);
});

it("resolves internal destination links and smoothly scrolls the target page into view", async () => {
  stubPdfEnvironment();
  const pageThreeRef = { num: 30, gen: 0 };
  const pageTwoRef = { num: 20, gen: 0 };
  mockNumPages = 3;
  mockDestinations = { "chapter-3": [pageThreeRef, { name: "Fit" }] };
  mockPageIndexes = new Map([
    [pageTwoRef, 1],
    [pageThreeRef, 2],
  ]);
  mockAnnotations = [
    {
      subtype: "Link",
      rect: [60, 700, 180, 740],
      dest: "chapter-3",
      overlaidText: "Chapter 3",
    },
    {
      subtype: "Link",
      rect: [60, 620, 180, 660],
      dest: [pageTwoRef, { name: "XYZ" }],
      overlaidText: "Chapter 2",
    },
  ];

  const scrolledSlots: Array<{ page: string | null; arg: unknown }> = [];
  HTMLElement.prototype.scrollIntoView = vi.fn(function (
    this: HTMLElement,
    arg?: boolean | ScrollIntoViewOptions,
  ) {
    scrolledSlots.push({ page: this.getAttribute("data-pdf-page"), arg });
  });

  render(<PdfPages pdf={new Uint8Array([37, 80, 68, 70])} onFailed={() => undefined} />);

  const pages = await screen.findByRole("region", { name: "Pages" });
  const ch3Link = await within(pages).findByRole("link", { name: "Chapter 3" });
  fireEvent.click(ch3Link);

  await waitFor(() =>
    expect(scrolledSlots).toContainEqual({
      page: "3",
      arg: { behavior: "smooth", block: "start" },
    }),
  );
  expect(screen.getByText("Page 3 of 3")).toBeInTheDocument();

  const ch2Link = within(pages).getByRole("link", { name: "Chapter 2" });
  fireEvent.click(ch2Link);

  await waitFor(() =>
    expect(scrolledSlots).toContainEqual({
      page: "2",
      arg: { behavior: "smooth", block: "start" },
    }),
  );
  expect(screen.getByText("Page 2 of 3")).toBeInTheDocument();
});
