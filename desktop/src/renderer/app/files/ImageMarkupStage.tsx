// Interactive image markup stage: freehand strokes, arrows, and numbered comment pins.
import { useRef, useState } from "react";
import { Icon, type IconName } from "../../components/icon";
import { Button } from "../../components/ui/button";
import {
  MARKUP_COLORS,
  type MarkupColor,
  type MarkupItem,
  type MarkupOutput,
  type MarkupPoint,
  type MarkupTool,
  compositeMarkupPng,
  formatMarkupPrompt,
  markedFileName,
  pinInkColor,
  pinRingColor,
} from "../../lib/image-markup";
import { cn } from "../../lib/utils";

const TOOLS: readonly {
  readonly id: MarkupTool;
  readonly label: string;
  readonly icon: IconName;
}[] = [
  { id: "pin", label: "Pin", icon: "pin" },
  { id: "draw", label: "Draw", icon: "pen" },
  { id: "arrow", label: "Arrow", icon: "right" },
];

const DEFAULT_COLOR: MarkupColor = "#e23d28";

type DraftItem = Extract<MarkupItem, { kind: "stroke" | "arrow" }>;

function pointOf(event: React.PointerEvent<SVGSVGElement>): MarkupPoint {
  const rect = event.currentTarget.getBoundingClientRect();
  if (rect.width > 0 && rect.height > 0) {
    return {
      x: Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)),
      y: Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height)),
    };
  }
  if (event.clientX !== 0 || event.clientY !== 0) {
    return {
      x: Math.min(1, Math.max(0, event.clientX / 1000)),
      y: Math.min(1, Math.max(0, event.clientY / 1000)),
    };
  }
  return { x: 0.5, y: 0.5 };
}

function arrowHeadPoints(
  sx: number,
  sy: number,
  ex: number,
  ey: number,
  headLength: number,
): string {
  const angle = Math.atan2(ey - sy, ex - sx);
  const wing = Math.PI / 6;
  const x1 = ex - headLength * Math.cos(angle - wing);
  const y1 = ey - headLength * Math.sin(angle - wing);
  const x2 = ex - headLength * Math.cos(angle + wing);
  const y2 = ey - headLength * Math.sin(angle + wing);
  return `${ex},${ey} ${x1},${y1} ${x2},${y2}`;
}

export function ImageMarkupStage({
  name,
  mediaType,
  bytes,
  attach,
  failed,
  captionId,
  onCancel,
  onApply,
}: {
  name: string;
  mediaType: string;
  bytes: Uint8Array | undefined;
  attach: (shown: HTMLImageElement | null) => (() => void) | undefined;
  failed: boolean;
  captionId: string;
  onCancel: () => void;
  onApply: (output: MarkupOutput) => void;
}) {
  const [tool, setTool] = useState<MarkupTool>("pin");
  const [color, setColor] = useState<MarkupColor>(DEFAULT_COLOR);
  const [items, setItems] = useState<MarkupItem[]>([]);
  const [draft, setDraft] = useState<DraftItem | null>(null);
  const [natural, setNatural] = useState({ width: 0, height: 0 });
  const [applying, setApplying] = useState(false);
  const nextItemId = useRef(1);

  const allocateId = (): string => {
    const id = `markup-${nextItemId.current}`;
    nextItemId.current += 1;
    return id;
  };

  const pins = items.filter((item) => item.kind === "pin");
  const vbWidth = natural.width > 0 ? natural.width : 1000;
  const vbHeight = natural.height > 0 ? natural.height : 1000;
  const minDim = Math.max(Math.min(vbWidth, vbHeight), 1);
  const strokeWidth = Math.max(3, minDim * 0.008);
  const headLength = Math.max(14, strokeWidth * 4.2);
  const pinRadius = Math.max(12, minDim * 0.026);

  const onPointerDown = (event: React.PointerEvent<SVGSVGElement>) => {
    if (event.button !== 0 || applying) return;
    const at = pointOf(event);
    if (tool === "pin") {
      setItems((prev) => [...prev, { kind: "pin", id: allocateId(), color, at, note: "" }]);
      return;
    }
    event.currentTarget.setPointerCapture?.(event.pointerId);
    if (tool === "draw") {
      setDraft({ kind: "stroke", id: allocateId(), color, points: [at] });
      return;
    }
    setDraft({ kind: "arrow", id: allocateId(), color, start: at, end: at });
  };

  const onPointerMove = (event: React.PointerEvent<SVGSVGElement>) => {
    if (!draft) return;
    const at = pointOf(event);
    if (draft.kind === "stroke") {
      setDraft({ ...draft, points: [...draft.points, at] });
      return;
    }
    setDraft({ ...draft, end: at });
  };

  const commitDraft = () => {
    if (!draft) return;
    const finished = draft;
    setDraft(null);
    if (finished.kind === "arrow") {
      const moved = Math.hypot(
        finished.end.x - finished.start.x,
        finished.end.y - finished.start.y,
      );
      if (moved < 0.002) return;
    }
    setItems((prev) => [...prev, finished]);
  };

  const undo = () => {
    setDraft(null);
    setItems((prev) => prev.slice(0, -1));
  };

  const clear = () => {
    setDraft(null);
    setItems([]);
  };

  const updatePinNote = (id: string, note: string) => {
    setItems((prev) =>
      prev.map((item) => (item.kind === "pin" && item.id === id ? { ...item, note } : item)),
    );
  };

  const removeItem = (id: string) => {
    setItems((prev) => prev.filter((item) => item.id !== id));
  };

  const apply = async () => {
    if (!bytes || items.length === 0 || applying) return;
    setApplying(true);
    const file = await compositeMarkupPng(bytes, mediaType, name, items).catch(() => null);
    setApplying(false);
    if (!file) return;
    const outputName = markedFileName(name);
    const prompt = formatMarkupPrompt(outputName, items);
    const pinCount = pins.length;
    const drawingCount = items.length - pinCount;
    onApply({ file, prompt, pinCount, drawingCount });
  };

  const renderedItems: readonly MarkupItem[] = draft ? [...items, draft] : items;
  const pinNumbers = new Map(pins.map((pin, index) => [pin.id, index + 1]));

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 px-6 pb-5">
      <div className="flex min-h-0 flex-1 items-center justify-center gap-4 overflow-hidden">
        <figure
          aria-labelledby={captionId}
          className="m-0 flex max-h-full min-h-0 min-w-0 flex-1 flex-col items-center justify-center"
        >
          {failed ? (
            <p role="status" className="m-0 text-center text-meta text-paper-2">
              Atlas couldn&apos;t open this picture.
            </p>
          ) : bytes ? (
            <div className="relative inline-flex max-h-[calc(100vh-220px)] max-w-full items-center justify-center overflow-hidden rounded-[10px] bg-paper-2 shadow-(--shadow-pop) select-none">
              <img
                ref={attach}
                alt={name}
                draggable={false}
                onLoad={(event) =>
                  setNatural({
                    width: event.currentTarget.naturalWidth,
                    height: event.currentTarget.naturalHeight,
                  })
                }
                className="block max-h-[calc(100vh-220px)] max-w-full object-contain select-none"
              />
              <svg
                data-testid="markup-canvas"
                aria-label="Image markup canvas"
                viewBox={`0 0 ${vbWidth} ${vbHeight}`}
                preserveAspectRatio="none"
                className="absolute inset-0 size-full cursor-crosshair touch-none"
                onPointerDown={onPointerDown}
                onPointerMove={onPointerMove}
                onPointerUp={commitDraft}
                onPointerCancel={commitDraft}
              >
                {renderedItems.map((item) => {
                  if (item.kind === "stroke") {
                    const [first] = item.points;
                    if (!first) return null;
                    if (item.points.length === 1) {
                      return (
                        <circle
                          key={item.id}
                          cx={first.x * vbWidth}
                          cy={first.y * vbHeight}
                          r={strokeWidth / 2}
                          fill={item.color}
                          pointerEvents="none"
                        />
                      );
                    }
                    const pointsAttr = item.points
                      .map((pt) => `${pt.x * vbWidth},${pt.y * vbHeight}`)
                      .join(" ");
                    return (
                      <polyline
                        key={item.id}
                        points={pointsAttr}
                        fill="none"
                        stroke={item.color}
                        strokeWidth={strokeWidth}
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        pointerEvents="none"
                      />
                    );
                  }
                  if (item.kind === "arrow") {
                    const sx = item.start.x * vbWidth;
                    const sy = item.start.y * vbHeight;
                    const ex = item.end.x * vbWidth;
                    const ey = item.end.y * vbHeight;
                    const angle = Math.atan2(ey - sy, ex - sx);
                    const shaftEndX = ex - Math.cos(angle) * (headLength * 0.6);
                    const shaftEndY = ey - Math.sin(angle) * (headLength * 0.6);
                    return (
                      <g key={item.id} pointerEvents="none">
                        <line
                          x1={sx}
                          y1={sy}
                          x2={shaftEndX}
                          y2={shaftEndY}
                          stroke={item.color}
                          strokeWidth={strokeWidth}
                          strokeLinecap="round"
                        />
                        <polygon
                          points={arrowHeadPoints(sx, sy, ex, ey, headLength)}
                          fill={item.color}
                        />
                      </g>
                    );
                  }
                  const pinNumber = pinNumbers.get(item.id) ?? 0;
                  const cx = item.at.x * vbWidth;
                  const cy = item.at.y * vbHeight;
                  return (
                    <g key={item.id} data-markup-pin={pinNumber} pointerEvents="none">
                      <circle
                        cx={cx}
                        cy={cy}
                        r={pinRadius}
                        fill={item.color}
                        stroke={pinRingColor(item.color)}
                        strokeWidth={Math.max(2, pinRadius * 0.16)}
                      />
                      <text
                        x={cx}
                        y={cy + pinRadius * 0.06}
                        textAnchor="middle"
                        dominantBaseline="central"
                        fill={pinInkColor(item.color)}
                        fontSize={Math.round(pinRadius * 1.1)}
                        fontWeight={700}
                      >
                        {pinNumber}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>
          ) : (
            <p role="status" className="m-0 text-center text-meta text-paper-2">
              Opening the picture
            </p>
          )}
          <figcaption
            id={captionId}
            className="mt-2.5 max-w-full truncate text-center text-meta text-paper-2"
          >
            {name}
          </figcaption>
        </figure>

        {pins.length > 0 && (
          <aside
            aria-label="Pin notes"
            className="flex max-h-[calc(100vh-220px)] w-72 flex-none flex-col gap-2 overflow-y-auto rounded-[14px] border border-hair-2 bg-paper p-3 shadow-(--shadow-card)"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-meta font-medium text-ink">Pin notes</span>
              <span className="text-faint tabular-nums text-ink-3">
                {pins.length === 1 ? "1 pin" : `${pins.length} pins`}
              </span>
            </div>
            <ul className="m-0 flex list-none flex-col gap-2 p-0">
              {pins.map((pin, index) => {
                const pinNumber = index + 1;
                return (
                  <li key={pin.id} className="flex items-center gap-2">
                    <span
                      aria-hidden="true"
                      style={{ backgroundColor: pin.color, color: pinInkColor(pin.color) }}
                      className="grid size-6 flex-none place-items-center rounded-full border border-hair-2 text-faint font-semibold tabular-nums"
                    >
                      {pinNumber}
                    </span>
                    <input
                      type="text"
                      aria-label={`Note for pin ${pinNumber}`}
                      placeholder="What should Atlas change here?"
                      value={pin.note}
                      onChange={(event) => updatePinNote(pin.id, event.target.value)}
                      className="min-w-0 flex-1 rounded-[6px] bg-paper-2 px-2.5 py-1.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] outline-none placeholder:text-ink-3 focus-visible:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
                    />
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-xs"
                      className="flex-none"
                      aria-label={`Remove pin ${pinNumber}`}
                      onClick={() => removeItem(pin.id)}
                    >
                      <Icon name="x" size="xs" />
                    </Button>
                  </li>
                );
              })}
            </ul>
          </aside>
        )}
      </div>

      <div className="flex flex-none justify-center">
        <div
          role="toolbar"
          aria-label="Markup tools"
          className="flex flex-wrap items-center justify-center gap-2 rounded-full bg-paper-2 px-2.5 py-1.5 shadow-(--shadow-raise)"
        >
          <div role="radiogroup" aria-label="Markup tool" className="flex items-center gap-1">
            {TOOLS.map((option) => (
              <button
                key={option.id}
                type="button"
                role="radio"
                aria-checked={tool === option.id}
                onClick={() => setTool(option.id)}
                className={cn(
                  "inline-flex cursor-pointer items-center gap-1.5 rounded-full px-3 py-1 text-meta font-medium transition-colors",
                  tool === option.id ? "bg-ink text-paper" : "text-ink-2 hover:text-ink",
                )}
              >
                <Icon name={option.icon} size="xs" />
                {option.label}
              </button>
            ))}
          </div>

          <span aria-hidden="true" className="h-4 w-px bg-hair-2" />

          <div
            role="radiogroup"
            aria-label="Markup color"
            className="flex items-center gap-1.5 px-1"
          >
            {MARKUP_COLORS.map((swatch) => (
              <button
                key={swatch.value}
                type="button"
                role="radio"
                aria-checked={color === swatch.value}
                aria-label={swatch.label}
                title={swatch.label}
                onClick={() => setColor(swatch.value)}
                style={{ backgroundColor: swatch.value }}
                className={cn(
                  "size-5 cursor-pointer rounded-full border border-hair-2 transition-transform",
                  color === swatch.value && "scale-110 ring-2 ring-ink ring-offset-1",
                )}
              />
            ))}
          </div>

          <span aria-hidden="true" className="h-4 w-px bg-hair-2" />

          <div className="flex items-center gap-1">
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={items.length === 0 || applying}
              onClick={undo}
            >
              <Icon name="undo" size="xs" />
              Undo
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={items.length === 0 || applying}
              onClick={clear}
            >
              <Icon name="trash" size="xs" />
              Clear
            </Button>
            <Button type="button" size="sm" variant="quiet" disabled={applying} onClick={onCancel}>
              Cancel markup
            </Button>
            <Button
              type="button"
              size="sm"
              variant="primary"
              disabled={!bytes || items.length === 0 || applying}
              onClick={() => void apply()}
            >
              <Icon name="check" size="xs" />
              Apply markup
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
