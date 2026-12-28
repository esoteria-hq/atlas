import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Diagram, Matrix2x2, Venn } from "../../src/canvas/kit/diagrams";
import { LIGHT, ThemeContext } from "../../src/canvas/kit/theme";
import { Markdown } from "../../src/renderer/components/markdown";
import { parseMermaidDiagram } from "../../src/renderer/components/mermaid-diagram";
import { ToastHost } from "../../src/renderer/components/toast";
import { copySvgAsPng, downloadSvgAsPng, svgToPngBytes } from "../../src/renderer/lib/svg-to-png";
import { setTheme } from "../../src/renderer/store/theme";

const PNG_MAGIC = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];

class FakeClipboardItem {
  readonly items: Record<string, Blob>;
  readonly types: readonly string[];

  constructor(items: Record<string, Blob>) {
    this.items = items;
    this.types = Object.keys(items);
  }

  async getType(type: string): Promise<Blob> {
    const blob = this.items[type];
    if (!blob) throw new Error(`Missing MIME type ${type}`);
    return blob;
  }
}

const originalClipboardItem = globalThis.ClipboardItem;
const originalAtlas = window.atlas;

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  setTheme("light");
  if (originalClipboardItem) {
    globalThis.ClipboardItem = originalClipboardItem;
  } else {
    Reflect.deleteProperty(globalThis, "ClipboardItem");
  }
  Object.defineProperty(window, "atlas", {
    value: originalAtlas,
    configurable: true,
    writable: true,
  });
});

function installClipboardMock() {
  const writtenItems: FakeClipboardItem[] = [];
  const write = vi.fn().mockImplementation(async (items: FakeClipboardItem[]) => {
    writtenItems.push(...items);
  });
  const writeText = vi.fn().mockResolvedValue(undefined);
  globalThis.ClipboardItem = FakeClipboardItem as unknown as typeof ClipboardItem;
  Object.defineProperty(navigator, "clipboard", {
    value: { write, writeText },
    configurable: true,
  });
  return { write, writeText, writtenItems };
}

function installCanvasRasterMock() {
  const fills: string[] = [];
  const ctx = {
    set fillStyle(color: string) {
      fills.push(color);
    },
    fillRect: vi.fn(),
    save: vi.fn(),
    scale: vi.fn(),
    drawImage: vi.fn(),
    restore: vi.fn(),
  } as unknown as CanvasRenderingContext2D;
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(ctx);
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((cb) => {
    cb(new Blob([new Uint8Array([...PNG_MAGIC, 0, 0, 0, 0])], { type: "image/png" }));
  });
  let seq = 0;
  const createObjectURL = vi.fn(() => `blob:diagram-test-${++seq}`);
  const revokeObjectURL = vi.fn();
  vi.stubGlobal("URL", { ...URL, createObjectURL, revokeObjectURL });
  class FakeImage {
    onload: (() => void) | null = null;
    onerror: (() => void) | null = null;
    set src(_value: string) {
      queueMicrotask(() => this.onload?.());
    }
  }
  vi.stubGlobal("Image", FakeImage);
  return { fills, createObjectURL, revokeObjectURL };
}

function mermaidFence(source: string): string {
  return `\`\`\`mermaid\n${source}\n\`\`\``;
}

describe("parseMermaidDiagram", () => {
  it("parses flowchart shapes, edge styles, labels, and directions", () => {
    const parsed = parseMermaidDiagram(
      [
        "flowchart LR",
        '  A["Start Here"] --> B(Validate)',
        "  B -->|Valid| C{Approve?}",
        "  C -.->|Retry| B",
        "  C ==> D((Ship))",
        "  D -- audit --- E[Log]",
      ].join("\n"),
    );

    expect(parsed).not.toBeNull();
    expect(parsed?.kind).toBe("flowchart");
    if (parsed?.kind !== "flowchart") return;

    expect(parsed.direction).toBe("LR");
    expect(parsed.nodes).toEqual([
      { id: "A", label: "Start Here", shape: "rect" },
      { id: "B", label: "Validate", shape: "round" },
      { id: "C", label: "Approve?", shape: "diamond" },
      { id: "D", label: "Ship", shape: "circle" },
      { id: "E", label: "Log", shape: "rect" },
    ]);
    expect(parsed.edges).toEqual([
      { from: "A", to: "B", label: null, style: "solid", directed: true },
      { from: "B", to: "C", label: "Valid", style: "solid", directed: true },
      { from: "C", to: "B", label: "Retry", style: "dashed", directed: true },
      { from: "C", to: "D", label: null, style: "thick", directed: true },
      { from: "D", to: "E", label: "audit", style: "open", directed: false },
    ]);
  });

  it("returns null for unsupported or incomplete streaming syntax", () => {
    expect(parseMermaidDiagram("")).toBeNull();
    expect(parseMermaidDiagram("gantt\n  title Plan\n  section A")).toBeNull();
    expect(parseMermaidDiagram("flowchart TD\n  A[Unclosed")).toBeNull();
    expect(parseMermaidDiagram("sequenceDiagram")).toBeNull();
    expect(parseMermaidDiagram("pie\n  title Only Title")).toBeNull();
  });
});

describe("Markdown Mermaid rendering", () => {
  it("renders flowchart TD, flowchart LR, sequenceDiagram, stateDiagram-v2, and pie as SVG diagrams", () => {
    const cases: Array<{ name: string; source: string; expectedLabels: string[] }> = [
      {
        name: "flowchart TD",
        source: ["flowchart TD", "  A[Intake] --> B{Approved?}", "  B -->|Yes| C((Done))"].join(
          "\n",
        ),
        expectedLabels: ["Intake", "Approved?", "Yes", "Done"],
      },
      {
        name: "flowchart LR",
        source: ["flowchart LR", "  Draft[Draft Spec] --> Review(Peer Review) ==> Live[Ship]"].join(
          "\n",
        ),
        expectedLabels: ["Draft Spec", "Peer Review", "Ship"],
      },
      {
        name: "sequenceDiagram",
        source: [
          "sequenceDiagram",
          "  participant U as User",
          "  participant A as Atlas",
          "  U->>A: Summarize Q4",
          "  A-->>U: Executive brief",
        ].join("\n"),
        expectedLabels: ["User", "Atlas", "Summarize Q4", "Executive brief"],
      },
      {
        name: "stateDiagram-v2",
        source: [
          "stateDiagram-v2",
          "  [*] --> Pending",
          "  Pending --> Settled : Approved",
          "  Settled --> [*]",
        ].join("\n"),
        expectedLabels: ["Pending", "Settled", "Approved"],
      },
      {
        name: "pie",
        source: [
          "pie",
          "  title Pipeline Split",
          '  "Enterprise" : 65',
          '  "Mid-Market" : 35',
        ].join("\n"),
        expectedLabels: ["Pipeline Split", "Enterprise (65%)", "Mid-Market (35%)"],
      },
    ];

    for (const item of cases) {
      const { container, unmount } = render(<Markdown text={mermaidFence(item.source)} />);
      const svg = container.querySelector('svg[role="img"]');
      expect(svg, `${item.name} should render <svg role="img">`).not.toBeNull();
      for (const label of item.expectedLabels) {
        expect(svg?.textContent, `${item.name} should contain "${label}"`).toContain(label);
      }
      unmount();
    }
  });

  it("toggles between Diagram and Code views with aria-pressed", () => {
    const source = "flowchart TD\n  A[Alpha] --> B[Beta]";
    const { container } = render(<Markdown text={mermaidFence(source)} />);

    expect(container.querySelector('svg[role="img"]')).not.toBeNull();
    expect(container.querySelector("pre code")).toBeNull();

    const toggle = screen.getByRole("button", { name: "Code" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    expect(toggle).toHaveTextContent("Diagram");
    expect(container.querySelector('svg[role="img"]')).toBeNull();
    expect(container.querySelector("pre code")?.textContent).toContain("A[Alpha] --> B[Beta]");

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(toggle).toHaveTextContent("Code");
    expect(container.querySelector('svg[role="img"]')).not.toBeNull();
  });

  it("copies PNG image via header button and right-click menu and saves PNG via Electron Downloads", async () => {
    installCanvasRasterMock();
    const { write, writtenItems } = installClipboardMock();
    const saveToDownloads = vi.fn().mockResolvedValue("/Users/test/Downloads/diagram.png");
    Object.defineProperty(window, "atlas", {
      value: { files: { saveToDownloads } },
      configurable: true,
      writable: true,
    });

    const source = "flowchart TD\n  A[Start] --> B[Finish]";
    const { container } = render(
      <>
        <Markdown text={mermaidFence(source)} />
        <ToastHost />
      </>,
    );

    const copyImageBtn = screen.getByRole("button", { name: "Copy diagram as PNG" });
    await act(async () => {
      fireEvent.click(copyImageBtn);
    });

    await waitFor(() => {
      expect(write).toHaveBeenCalledTimes(1);
    });
    expect(writtenItems[0]?.types).toEqual(["image/png"]);
    expect(copyImageBtn).toHaveTextContent("Copied");
    expect(screen.getByRole("status")).toHaveTextContent("Copied diagram as PNG");

    const svg = container.querySelector('svg[role="img"]');
    expect(svg).not.toBeNull();
    fireEvent.contextMenu(svg as Element, { clientX: 120, clientY: 80 });

    const menu = screen.getByRole("menu", { name: "Diagram actions" });
    expect(menu).toBeInTheDocument();

    await act(async () => {
      fireEvent.click(screen.getByRole("menuitem", { name: "Copy image (PNG)" }));
    });
    await waitFor(() => {
      expect(write).toHaveBeenCalledTimes(2);
    });
    expect(screen.queryByRole("menu")).toBeNull();

    fireEvent.contextMenu(svg as Element, { clientX: 140, clientY: 90 });
    await act(async () => {
      fireEvent.click(screen.getByRole("menuitem", { name: "Download PNG" }));
    });

    await waitFor(() => {
      expect(saveToDownloads).toHaveBeenCalledTimes(1);
    });
    const [savedName, savedBytes] = saveToDownloads.mock.calls[0] as [string, Uint8Array];
    expect(savedName).toBe("diagram.png");
    expect(savedBytes).toBeInstanceOf(Uint8Array);
    expect(Array.from(savedBytes.slice(0, 8))).toEqual(PNG_MAGIC);
    expect(screen.getByRole("status")).toHaveTextContent("Saved diagram.png");

    // Verify Escape closes the context menu cleanly.
    fireEvent.contextMenu(svg as Element, { clientX: 100, clientY: 100 });
    expect(screen.getByRole("menu")).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("falls back cleanly to raw code when Mermaid syntax is unsupported or incomplete", () => {
    const unsupported = "gantt\n  title Q4 Roadmap\n  section Launch";
    const { container, rerender } = render(<Markdown text={mermaidFence(unsupported)} />);

    expect(container.querySelector('svg[role="img"]')).toBeNull();
    expect(container.querySelector(".markdown-code-lang")?.textContent).toBe("mermaid");
    expect(container.querySelector("pre code")?.textContent).toContain("Q4 Roadmap");

    const midStream = "flowchart TD\n  A[Streaming node";
    rerender(<Markdown text={mermaidFence(midStream)} />);
    expect(container.querySelector('svg[role="img"]')).toBeNull();
    expect(container.querySelector("pre code")?.textContent).toContain("Streaming node");
  });
});

describe("svg-to-png utilities", () => {
  it("encodes valid PNG bytes in both light and dark themes and supports browser download fallback", async () => {
    const { fills, createObjectURL, revokeObjectURL } = installCanvasRasterMock();
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 200 100");
    document.body.appendChild(svg);

    setTheme("light");
    const lightBytes = await svgToPngBytes(svg);
    expect(Array.from(lightBytes.slice(0, 8))).toEqual(PNG_MAGIC);

    setTheme("dark");
    const darkBytes = await svgToPngBytes(svg);
    expect(Array.from(darkBytes.slice(0, 8))).toEqual(PNG_MAGIC);
    expect(fills).toEqual(["#ffffff", "#121117"]);

    Object.defineProperty(window, "atlas", {
      value: undefined,
      configurable: true,
      writable: true,
    });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const urlsBeforeDownload = createObjectURL.mock.calls.length;

    const downloaded = await downloadSvgAsPng(svg, "architecture.png");
    expect(downloaded).toBe(true);
    expect(createObjectURL.mock.calls.length).toBe(urlsBeforeDownload + 2);
    expect(clickSpy).toHaveBeenCalledTimes(1);
    const downloadUrl = createObjectURL.mock.results.at(-1)?.value as string;
    expect(revokeObjectURL).toHaveBeenCalledWith(downloadUrl);

    const { write } = installClipboardMock();
    expect(await copySvgAsPng(svg)).toBe(true);
    expect(write).toHaveBeenCalledTimes(1);

    svg.remove();
  });

  it("fails cleanly instead of fabricating a 1x1 PNG when Canvas 2D is unavailable or Image decoding fails", async () => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 200 100");
    document.body.appendChild(svg);

    const { write } = installClipboardMock();
    const saveToDownloads = vi.fn().mockResolvedValue("/Users/test/Downloads/diagram.png");
    Object.defineProperty(window, "atlas", {
      value: { files: { saveToDownloads } },
      configurable: true,
      writable: true,
    });
    const onFeedback = vi.fn();

    await expect(svgToPngBytes(svg)).rejects.toThrow();
    expect(await copySvgAsPng(svg, { onFeedback })).toBe(false);
    expect(await downloadSvgAsPng(svg, "diagram.png", { onFeedback })).toBe(false);
    expect(write).not.toHaveBeenCalled();
    expect(saveToDownloads).not.toHaveBeenCalled();
    expect(onFeedback).not.toHaveBeenCalled();

    const ctx = {
      fillStyle: "",
      fillRect: vi.fn(),
      save: vi.fn(),
      scale: vi.fn(),
      drawImage: vi.fn(),
      restore: vi.fn(),
    } as unknown as CanvasRenderingContext2D;
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(ctx);
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL: vi.fn().mockReturnValue("blob:broken-svg"),
      revokeObjectURL: vi.fn(),
    });
    class BrokenImage {
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      set src(_value: string) {
        queueMicrotask(() => this.onerror?.());
      }
    }
    vi.stubGlobal("Image", BrokenImage);

    await expect(svgToPngBytes(svg)).rejects.toThrow();
    expect(await copySvgAsPng(svg, { onFeedback })).toBe(false);
    expect(await downloadSvgAsPng(svg, "diagram.png", { onFeedback })).toBe(false);
    expect(write).not.toHaveBeenCalled();
    expect(saveToDownloads).not.toHaveBeenCalled();
    expect(onFeedback).not.toHaveBeenCalled();

    svg.remove();
  });
});

describe("Canvas kit diagrams PNG export", () => {
  it("opens right-click PNG export menu on Canvas Diagram, Matrix2x2, and Venn", async () => {
    const { write, writtenItems } = installClipboardMock();
    const createObjectURL = vi.fn().mockReturnValue("blob:canvas-diagram");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { ...URL, createObjectURL, revokeObjectURL });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    render(
      <ThemeContext.Provider value={LIGHT}>
        <Diagram
          nodes={[
            { id: "a", label: "Lead" },
            { id: "b", label: "Closed Won" },
          ]}
          edges={[{ from: "a", to: "b", label: "Convert" }]}
        />
        <Matrix2x2
          axes={{ x: ["Low Effort", "High Effort"], y: ["Low Impact", "High Impact"] }}
          points={[{ label: "Quick Win", x: 0.2, y: 0.85 }]}
        />
        <Venn
          sets={[
            { label: "Sales", count: 12 },
            { label: "Support", count: 8 },
          ]}
          overlap={3}
        />
      </ThemeContext.Provider>,
    );

    const diagramSvg = screen.getByRole("img", { name: "Diagram" });
    fireEvent.contextMenu(diagramSvg, { clientX: 50, clientY: 60 });
    expect(screen.getByRole("menu", { name: "Diagram actions" })).toBeInTheDocument();

    await act(async () => {
      fireEvent.click(screen.getByRole("menuitem", { name: "Copy image (PNG)" }));
    });
    await waitFor(() => {
      expect(write).toHaveBeenCalledTimes(1);
    });
    expect(writtenItems[0]?.types).toEqual(["image/png"]);

    fireEvent.contextMenu(diagramSvg, { clientX: 50, clientY: 60 });
    await act(async () => {
      fireEvent.click(screen.getByRole("menuitem", { name: "Download PNG" }));
    });
    await waitFor(() => {
      expect(clickSpy).toHaveBeenCalledTimes(1);
    });

    // Verify Matrix2x2 and Venn also open the right-click menu cleanly in dark theme too.
    const matrixSvg = screen.getByRole("img", { name: "Two by two matrix" });
    fireEvent.contextMenu(matrixSvg, { clientX: 70, clientY: 80 });
    expect(screen.getByRole("menu", { name: "Diagram actions" })).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();

    const vennSvg = screen.getByRole("img", { name: "Venn diagram" });
    fireEvent.contextMenu(vennSvg, { clientX: 90, clientY: 90 });
    expect(screen.getByRole("menu", { name: "Diagram actions" })).toBeInTheDocument();
  });
});
