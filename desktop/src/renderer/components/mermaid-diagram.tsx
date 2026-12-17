// Interactive Mermaid diagram block with Diagram/Code toggle and PNG clipboard/file export.
import { type MouseEvent as ReactMouseEvent, useEffect, useId, useRef, useState } from "react";
import { copySvgAsPng, downloadSvgAsPng } from "../lib/svg-to-png";
import { useTimer } from "../lib/timers";
import { useTheme } from "../store/theme";
import { FlowchartSvg, paletteFor } from "./mermaid-flow-svg";
import { PieSvg, SequenceSvg, StateSvg } from "./mermaid-other-svg";
import { parseMermaidDiagram } from "./mermaid-parser";
import { toast } from "./toast";

export { parseMermaidDiagram };

const COPY_FEEDBACK_MS = 1800;

// ---- Interactive Mermaid block ----

type CopyAction = "image" | "source";

interface MenuPosition {
  x: number;
  y: number;
}

export function MermaidDiagramBlock({ code }: { code: string }) {
  const { resolved } = useTheme();
  const palette = paletteFor(resolved);
  const diagram = parseMermaidDiagram(code);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const timer = useTimer();
  const markerBase = useId().replace(/:/g, "");
  const [showCode, setShowCode] = useState(false);
  const [copiedAction, setCopiedAction] = useState<CopyAction | null>(null);
  const [menu, setMenu] = useState<MenuPosition | null>(null);

  useEffect(() => {
    if (!menu) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMenu(null);
    };
    const onPointerDown = (event: MouseEvent) => {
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
    document.addEventListener("mousedown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onPointerDown);
    };
  }, [menu]);

  const markCopied = (action: CopyAction) => {
    setCopiedAction(action);
    timer.start(COPY_FEEDBACK_MS, () => setCopiedAction(null));
  };

  const copySource = () => {
    if (!code || typeof navigator === "undefined" || !navigator.clipboard?.writeText) return;
    void navigator.clipboard.writeText(code).then(
      () => markCopied("source"),
      () => undefined,
    );
  };

  const copyImage = () => {
    setMenu(null);
    const svg = svgRef.current;
    if (!svg) return;
    void copySvgAsPng(svg, {
      background: palette.bg,
      onFeedback: (message) => toast(message),
    }).then((ok) => {
      if (ok) markCopied("image");
    });
  };

  const downloadImage = () => {
    setMenu(null);
    const svg = svgRef.current;
    if (!svg) return;
    void downloadSvgAsPng(svg, "diagram.png", {
      background: palette.bg,
      onFeedback: (message) => toast(message),
    });
  };

  const openContextMenu = (event: ReactMouseEvent<HTMLDivElement>) => {
    event.preventDefault();
    setMenu({ x: event.clientX, y: event.clientY });
  };

  if (!diagram) {
    return (
      <div className="markdown-code">
        <div className="markdown-code-bar select-none" data-copy-ignore="true">
          <span className="markdown-code-lang">mermaid</span>
          <button
            type="button"
            className="markdown-copy"
            data-copied={copiedAction === "source" ? "true" : undefined}
            aria-label={copiedAction === "source" ? "Copied Mermaid source" : "Copy Mermaid source"}
            onClick={copySource}
          >
            {copiedAction === "source" ? "Copied" : "Copy"}
          </button>
        </div>
        <pre>
          <code className="language-mermaid">{code}</code>
        </pre>
      </div>
    );
  }

  const markerId = `mermaid-arrow-${markerBase}`;
  const openMarkerId = `mermaid-open-${markerBase}`;

  return (
    <div className="markdown-code">
      <div className="markdown-code-bar select-none" data-copy-ignore="true">
        <span className="markdown-code-lang">mermaid</span>
        <div className="markdown-table-actions">
          <button
            type="button"
            className="markdown-copy"
            aria-pressed={showCode}
            onClick={() => {
              setMenu(null);
              setShowCode((prev) => !prev);
            }}
          >
            {showCode ? "Diagram" : "Code"}
          </button>
          {!showCode ? (
            <>
              <button
                type="button"
                className="markdown-copy"
                data-copied={copiedAction === "image" ? "true" : undefined}
                aria-label={
                  copiedAction === "image" ? "Copied diagram as PNG" : "Copy diagram as PNG"
                }
                onClick={copyImage}
              >
                {copiedAction === "image" ? "Copied" : "Copy image"}
              </button>
              <button
                type="button"
                className="markdown-copy"
                aria-label="Download diagram as PNG"
                onClick={downloadImage}
              >
                Download PNG
              </button>
            </>
          ) : null}
          <button
            type="button"
            className="markdown-copy"
            data-copied={copiedAction === "source" ? "true" : undefined}
            aria-label={copiedAction === "source" ? "Copied Mermaid source" : "Copy Mermaid source"}
            onClick={copySource}
          >
            {copiedAction === "source" ? "Copied" : "Copy"}
          </button>
        </div>
      </div>

      {showCode ? (
        <pre>
          <code className="language-mermaid">{code}</code>
        </pre>
      ) : (
        <div className="relative overflow-x-auto p-4" onContextMenu={openContextMenu}>
          {diagram.kind === "flowchart" ? (
            <FlowchartSvg diagram={diagram} palette={palette} markerId={markerId} svgRef={svgRef} />
          ) : diagram.kind === "sequence" ? (
            <SequenceSvg
              diagram={diagram}
              palette={palette}
              markerId={markerId}
              openMarkerId={openMarkerId}
              svgRef={svgRef}
            />
          ) : diagram.kind === "state" ? (
            <StateSvg diagram={diagram} palette={palette} markerId={markerId} svgRef={svgRef} />
          ) : (
            <PieSvg diagram={diagram} palette={palette} svgRef={svgRef} />
          )}

          {menu ? (
            <div
              ref={menuRef}
              role="menu"
              aria-label="Diagram actions"
              data-copy-ignore="true"
              style={{ left: menu.x, top: menu.y }}
              className="fixed z-61 flex min-w-[176px] flex-col rounded-[10px] border border-hair bg-paper-2 p-1 shadow-pop select-none"
            >
              <button
                type="button"
                role="menuitem"
                data-raw="row"
                className="flex h-8 w-full cursor-pointer items-center rounded-[6px] px-2.5 text-left text-meta text-ink hover:bg-paper-3 focus-visible:bg-paper-3 focus-visible:outline-none"
                onClick={copyImage}
              >
                Copy image (PNG)
              </button>
              <button
                type="button"
                role="menuitem"
                data-raw="row"
                className="flex h-8 w-full cursor-pointer items-center rounded-[6px] px-2.5 text-left text-meta text-ink hover:bg-paper-3 focus-visible:bg-paper-3 focus-visible:outline-none"
                onClick={downloadImage}
              >
                Download PNG
              </button>
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
