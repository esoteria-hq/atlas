// Pure image markup model, prompt formatting, canvas renderer, and PNG compositor.

export type MarkupColor = "#e23d28" | "#ff8a3d" | "#68c4ff" | "#121117" | "#ffffff";

export const MARKUP_COLORS: readonly { readonly value: MarkupColor; readonly label: string }[] = [
  { value: "#e23d28", label: "Red" },
  { value: "#ff8a3d", label: "Orange" },
  { value: "#68c4ff", label: "Blue" },
  { value: "#121117", label: "Ink" },
  { value: "#ffffff", label: "White" },
];

export type MarkupTool = "pin" | "draw" | "arrow";

export type MarkupPoint = { readonly x: number; readonly y: number };

export type MarkupItem =
  | {
      readonly kind: "stroke";
      readonly id: string;
      readonly color: MarkupColor;
      readonly points: readonly MarkupPoint[];
    }
  | {
      readonly kind: "arrow";
      readonly id: string;
      readonly color: MarkupColor;
      readonly start: MarkupPoint;
      readonly end: MarkupPoint;
    }
  | {
      readonly kind: "pin";
      readonly id: string;
      readonly color: MarkupColor;
      readonly at: MarkupPoint;
      readonly note: string;
    };

export type MarkupOutput = {
  readonly file: File;
  readonly prompt: string;
  readonly pinCount: number;
  readonly drawingCount: number;
};

const clamp01 = (value: number): number => Math.min(1, Math.max(0, value));

export function pinInkColor(color: MarkupColor): "#121117" | "#ffffff" {
  return color === "#ffffff" || color === "#68c4ff" ? "#121117" : "#ffffff";
}

export function pinRingColor(color: MarkupColor): "#121117" | "#ffffff" {
  return color === "#ffffff" ? "#121117" : "#ffffff";
}

export function markedFileName(name: string): string {
  const trimmed = name.trim() || "image";
  const lastDot = trimmed.lastIndexOf(".");
  const rawStem = lastDot > 0 ? trimmed.slice(0, lastDot) : trimmed;
  const stem = rawStem.replace(/-marked$/i, "") || "image";
  return `${stem}-marked.png`;
}

export function formatMarkupPrompt(fileName: string, items: readonly MarkupItem[]): string {
  const pins = items.filter((item) => item.kind === "pin");
  if (pins.length === 0) return "";
  const lines = pins.map((pin, index) => {
    const xPct = Math.round(clamp01(pin.at.x) * 100);
    const yPct = Math.round(clamp01(pin.at.y) * 100);
    const note = pin.note.trim();
    const head = `Pin ${index + 1} (${xPct}%, ${yPct}%)`;
    return note ? `${head}: ${note}` : head;
  });
  return `Marked up ${fileName}:\n${lines.join("\n")}`;
}

export function appendMarkupPrompt(current: string, prompt: string): string {
  const trimmedPrompt = prompt.trim();
  if (!trimmedPrompt) return current;
  if (!current.trim()) return trimmedPrompt;
  return `${current.trimEnd()}\n\n${trimmedPrompt}`;
}

export function drawMarkupOnContext(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  items: readonly MarkupItem[],
): void {
  const minDim = Math.max(Math.min(width, height), 1);
  const strokeWidth = Math.max(3, minDim * 0.008);
  const headLength = Math.max(14, strokeWidth * 4.2);
  const pinRadius = Math.max(12, minDim * 0.026);
  let pinNumber = 0;

  for (const item of items) {
    if (item.kind === "stroke") {
      const [first, ...rest] = item.points;
      if (!first) continue;
      ctx.save();
      ctx.strokeStyle = item.color;
      ctx.fillStyle = item.color;
      ctx.lineWidth = strokeWidth;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.beginPath();
      if (rest.length === 0) {
        ctx.arc(
          clamp01(first.x) * width,
          clamp01(first.y) * height,
          strokeWidth / 2,
          0,
          Math.PI * 2,
        );
        ctx.fill();
      } else {
        ctx.moveTo(clamp01(first.x) * width, clamp01(first.y) * height);
        for (const point of rest) {
          ctx.lineTo(clamp01(point.x) * width, clamp01(point.y) * height);
        }
        ctx.stroke();
      }
      ctx.restore();
      continue;
    }

    if (item.kind === "arrow") {
      const sx = clamp01(item.start.x) * width;
      const sy = clamp01(item.start.y) * height;
      const ex = clamp01(item.end.x) * width;
      const ey = clamp01(item.end.y) * height;
      const angle = Math.atan2(ey - sy, ex - sx);
      const wing = Math.PI / 6;
      const shaftEndX = ex - Math.cos(angle) * (headLength * 0.6);
      const shaftEndY = ey - Math.sin(angle) * (headLength * 0.6);

      ctx.save();
      ctx.strokeStyle = item.color;
      ctx.fillStyle = item.color;
      ctx.lineWidth = strokeWidth;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.lineTo(shaftEndX, shaftEndY);
      ctx.stroke();

      ctx.beginPath();
      ctx.moveTo(ex, ey);
      ctx.lineTo(
        ex - headLength * Math.cos(angle - wing),
        ey - headLength * Math.sin(angle - wing),
      );
      ctx.lineTo(
        ex - headLength * Math.cos(angle + wing),
        ey - headLength * Math.sin(angle + wing),
      );
      ctx.closePath();
      ctx.fill();
      ctx.restore();
      continue;
    }

    pinNumber += 1;
    const cx = clamp01(item.at.x) * width;
    const cy = clamp01(item.at.y) * height;
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, pinRadius, 0, Math.PI * 2);
    ctx.fillStyle = item.color;
    ctx.fill();
    ctx.lineWidth = Math.max(2, pinRadius * 0.16);
    ctx.strokeStyle = pinRingColor(item.color);
    ctx.stroke();

    ctx.fillStyle = pinInkColor(item.color);
    ctx.font = `700 ${Math.round(pinRadius * 1.1)}px system-ui, -apple-system, sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(String(pinNumber), cx, cy + pinRadius * 0.04);
    ctx.restore();
  }
}

type DecodedSource = {
  readonly source: CanvasImageSource;
  readonly width: number;
  readonly height: number;
  readonly dispose: () => void;
};

async function decodeImage(blob: Blob): Promise<DecodedSource | null> {
  if (typeof createImageBitmap === "function") {
    try {
      const bitmap = await createImageBitmap(blob);
      if (bitmap.width > 0 && bitmap.height > 0) {
        return {
          source: bitmap,
          width: bitmap.width,
          height: bitmap.height,
          dispose: () => bitmap.close(),
        };
      }
      bitmap.close();
    } catch {
      // Fall through to HTMLImageElement decoding when createImageBitmap rejects.
    }
  }
  if (typeof Image === "undefined" || typeof URL.createObjectURL !== "function") return null;
  const objectUrl = URL.createObjectURL(blob);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const element = new Image();
      element.onload = () => resolve(element);
      element.onerror = () => reject(new Error("decode failed"));
      element.src = objectUrl;
    });
    if (img.naturalWidth <= 0 || img.naturalHeight <= 0) {
      URL.revokeObjectURL(objectUrl);
      return null;
    }
    return {
      source: img,
      width: img.naturalWidth,
      height: img.naturalHeight,
      dispose: () => URL.revokeObjectURL(objectUrl),
    };
  } catch {
    URL.revokeObjectURL(objectUrl);
    return null;
  }
}

function fallbackPng(sourceBytes: Uint8Array, fileName: string): File {
  return new File([new Uint8Array(sourceBytes)], markedFileName(fileName), {
    type: "image/png",
    lastModified: Date.now(),
  });
}

function get2dContext(canvas: HTMLCanvasElement): CanvasRenderingContext2D | null {
  try {
    return canvas.getContext("2d");
  } catch {
    return null;
  }
}

export async function compositeMarkupPng(
  sourceBytes: Uint8Array,
  mediaType: string,
  fileName: string,
  items: readonly MarkupItem[],
): Promise<File> {
  if (typeof document === "undefined") return fallbackPng(sourceBytes, fileName);
  const canvas = document.createElement("canvas");
  if (!get2dContext(canvas) || typeof canvas.toBlob !== "function") {
    return fallbackPng(sourceBytes, fileName);
  }

  const blob = new Blob([new Uint8Array(sourceBytes)], { type: mediaType || "image/png" });
  const decoded = await decodeImage(blob);
  if (!decoded) return fallbackPng(sourceBytes, fileName);
  try {
    canvas.width = decoded.width;
    canvas.height = decoded.height;
    const sizedCtx = canvas.getContext("2d");
    if (!sizedCtx) return fallbackPng(sourceBytes, fileName);
    sizedCtx.drawImage(decoded.source, 0, 0, decoded.width, decoded.height);
    drawMarkupOnContext(sizedCtx, decoded.width, decoded.height, items);
    const pngBlob = await new Promise<Blob | null>((resolve) => {
      try {
        canvas.toBlob((result) => resolve(result), "image/png");
      } catch {
        resolve(null);
      }
    });
    if (!pngBlob) return fallbackPng(sourceBytes, fileName);
    return new File([pngBlob], markedFileName(fileName), {
      type: "image/png",
      lastModified: Date.now(),
    });
  } finally {
    decoded.dispose();
  }
}
