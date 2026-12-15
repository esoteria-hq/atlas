// Interactive software-projected 3D viewport on <canvas>: headless-safe, CSP-safe, and
// printable to PDF with zero WebGL or external dependencies.
import {
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
  type WheelEvent,
  useEffect,
  useRef,
  useState,
} from "react";
import { placed } from "./place";
import { type CanvasTheme, seriesColour, useCanvasTheme } from "./theme";

export interface Scene3DBar {
  x: number;
  z: number;
  value: number;
  label?: string;
  width?: number;
  depth?: number;
  series?: number;
}

export interface Scene3DBox {
  x: number;
  y: number;
  z: number;
  dx: number;
  dy: number;
  dz: number;
  label?: string;
  series?: number;
}

export interface Scene3DPoint {
  x: number;
  y: number;
  z: number;
  label?: string;
  size?: number;
  series?: number;
}

export interface Scene3DLine {
  from: [number, number, number];
  to: [number, number, number];
  label?: string;
  dashed?: boolean;
  series?: number;
}

export interface Scene3DAxes {
  x?: string;
  y?: string;
  z?: string;
  grid?: boolean;
}

export interface Scene3DProps {
  bars?: Scene3DBar[];
  boxes?: Scene3DBox[];
  points?: Scene3DPoint[];
  lines?: Scene3DLine[];
  axes?: Scene3DAxes | boolean;
  height?: number;
  yaw?: number;
  pitch?: number;
  zoom?: number;
  caption?: string;
}

interface Vec3 {
  x: number;
  y: number;
  z: number;
}

interface Projected {
  sx: number;
  sy: number;
  cz: number;
}

type DrawItem =
  | {
      kind: "face";
      depth: number;
      pts: [Projected, Projected, Projected, Projected];
      fill: string;
      stroke: string;
    }
  | {
      kind: "line";
      depth: number;
      a: Projected;
      b: Projected;
      stroke: string;
      width: number;
      dashed: boolean;
    }
  | {
      kind: "point";
      depth: number;
      p: Projected;
      radius: number;
      fill: string;
      stroke: string;
      label?: string;
    };

const DEFAULT_YAW = 0.65;
const DEFAULT_PITCH = 0.42;
const DEFAULT_ZOOM = 1;

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function shadeHex(color: string, factor: number): string {
  const raw = color.trim();
  if (!raw.startsWith("#")) return color;
  const hex =
    raw.length === 4 ? [raw[1], raw[1], raw[2], raw[2], raw[3], raw[3]].join("") : raw.slice(1, 7);
  if (hex.length !== 6) return color;
  const parsed = Number.parseInt(hex, 16);
  if (Number.isNaN(parsed)) return color;
  const r = clamp(Math.round(((parsed >> 16) & 255) * factor), 0, 255);
  const g = clamp(Math.round(((parsed >> 8) & 255) * factor), 0, 255);
  const b = clamp(Math.round((parsed & 255) * factor), 0, 255);
  return `rgb(${r}, ${g}, ${b})`;
}

interface Bounds3 {
  minX: number;
  maxX: number;
  minY: number;
  maxY: number;
  minZ: number;
  maxZ: number;
}

function sceneBounds(props: Scene3DProps): Bounds3 {
  const xs: number[] = [];
  const ys: number[] = [];
  const zs: number[] = [];
  for (const bar of props.bars ?? []) {
    const hw = (bar.width ?? 0.6) / 2;
    const hd = (bar.depth ?? 0.6) / 2;
    xs.push(bar.x - hw, bar.x + hw);
    ys.push(0, bar.value);
    zs.push(bar.z - hd, bar.z + hd);
  }
  for (const box of props.boxes ?? []) {
    xs.push(box.x, box.x + box.dx);
    ys.push(box.y, box.y + box.dy);
    zs.push(box.z, box.z + box.dz);
  }
  for (const pt of props.points ?? []) {
    xs.push(pt.x);
    ys.push(pt.y);
    zs.push(pt.z);
  }
  for (const line of props.lines ?? []) {
    xs.push(line.from[0], line.to[0]);
    ys.push(line.from[1], line.to[1]);
    zs.push(line.from[2], line.to[2]);
  }
  if (xs.length === 0) {
    return { minX: -1, maxX: 1, minY: 0, maxY: 2, minZ: -1, maxZ: 1 };
  }
  const minX = xs.reduce((a, b) => Math.min(a, b), xs[0] ?? 0);
  const maxX = xs.reduce((a, b) => Math.max(a, b), xs[0] ?? 0);
  const minY = ys.reduce((a, b) => Math.min(a, b), ys[0] ?? 0);
  const maxY = ys.reduce((a, b) => Math.max(a, b), ys[0] ?? 0);
  const minZ = zs.reduce((a, b) => Math.min(a, b), zs[0] ?? 0);
  const maxZ = zs.reduce((a, b) => Math.max(a, b), zs[0] ?? 0);
  return {
    minX,
    maxX: maxX === minX ? minX + 1 : maxX,
    minY,
    maxY: maxY === minY ? minY + 1 : maxY,
    minZ,
    maxZ: maxZ === minZ ? minZ + 1 : maxZ,
  };
}

function projectPoint(
  p: Vec3,
  bounds: Bounds3,
  yaw: number,
  pitch: number,
  zoom: number,
  width: number,
  height: number,
): Projected {
  const span = Math.max(
    bounds.maxX - bounds.minX,
    bounds.maxY - bounds.minY,
    bounds.maxZ - bounds.minZ,
    1e-6,
  );
  const nx = ((p.x - (bounds.minX + bounds.maxX) / 2) / span) * 2;
  const ny = ((p.y - (bounds.minY + bounds.maxY) / 2) / span) * 2;
  const nz = ((p.z - (bounds.minZ + bounds.maxZ) / 2) / span) * 2;

  const cosY = Math.cos(yaw);
  const sinY = Math.sin(yaw);
  const rx = nx * cosY - nz * sinY;
  const rz = nx * sinY + nz * cosY;

  const cosP = Math.cos(pitch);
  const sinP = Math.sin(pitch);
  const ry = ny * cosP - rz * sinP;
  const cz = ny * sinP + rz * cosP;

  const dist = 4.6;
  const factor = (Math.min(width, height) * 0.85 * zoom) / Math.max(0.6, dist - cz);
  return {
    sx: width / 2 + rx * factor,
    sy: height / 2 - ry * factor,
    cz,
  };
}

function pushBox(
  items: DrawItem[],
  x: number,
  y: number,
  z: number,
  dx: number,
  dy: number,
  dz: number,
  baseColor: string,
  strokeColor: string,
  proj: (v: Vec3) => Projected,
): void {
  const corners: [Vec3, Vec3, Vec3, Vec3, Vec3, Vec3, Vec3, Vec3] = [
    { x, y, z },
    { x: x + dx, y, z },
    { x: x + dx, y: y + dy, z },
    { x, y: y + dy, z },
    { x, y, z: z + dz },
    { x: x + dx, y, z: z + dz },
    { x: x + dx, y: y + dy, z: z + dz },
    { x, y: y + dy, z: z + dz },
  ];
  const p = corners.map(proj);
  const faces: ReadonlyArray<{ idx: [number, number, number, number]; shade: number }> = [
    { idx: [0, 1, 2, 3], shade: 0.84 },
    { idx: [4, 5, 6, 7], shade: 0.94 },
    { idx: [0, 1, 5, 4], shade: 0.72 },
    { idx: [3, 2, 6, 7], shade: 1.05 },
    { idx: [0, 3, 7, 4], shade: 0.78 },
    { idx: [1, 2, 6, 5], shade: 0.9 },
  ];
  for (const face of faces) {
    const p0 = p[face.idx[0]];
    const p1 = p[face.idx[1]];
    const p2 = p[face.idx[2]];
    const p3 = p[face.idx[3]];
    if (!p0 || !p1 || !p2 || !p3) continue;
    // Backface test in screen space (shoelace area) skips rear faces of closed boxes.
    const cross = (p1.sx - p0.sx) * (p2.sy - p0.sy) - (p1.sy - p0.sy) * (p2.sx - p0.sx);
    if (Math.abs(cross) < 0.01) continue;
    const depth = (p0.cz + p1.cz + p2.cz + p3.cz) / 4;
    items.push({
      kind: "face",
      depth,
      pts: [p0, p1, p2, p3],
      fill: shadeHex(baseColor, face.shade),
      stroke: strokeColor,
    });
  }
}

function drawScene(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  props: Scene3DProps,
  yaw: number,
  pitch: number,
  zoom: number,
  theme: CanvasTheme,
): void {
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = theme.bg.base;
  ctx.fillRect(0, 0, width, height);

  const bounds = sceneBounds(props);
  const proj = (v: Vec3) => projectPoint(v, bounds, yaw, pitch, zoom, width, height);
  const items: DrawItem[] = [];

  const axesOpt = props.axes === true ? { grid: true } : props.axes;
  if (axesOpt) {
    const floorY = bounds.minY;
    if (axesOpt.grid !== false) {
      const steps = 4;
      for (let i = 0; i <= steps; i += 1) {
        const t = i / steps;
        const gx = bounds.minX + (bounds.maxX - bounds.minX) * t;
        const gz = bounds.minZ + (bounds.maxZ - bounds.minZ) * t;
        const ax = proj({ x: gx, y: floorY, z: bounds.minZ });
        const bx = proj({ x: gx, y: floorY, z: bounds.maxZ });
        items.push({
          kind: "line",
          depth: (ax.cz + bx.cz) / 2 - 2,
          a: ax,
          b: bx,
          stroke: theme.border.subtle,
          width: 1,
          dashed: false,
        });
        const az = proj({ x: bounds.minX, y: floorY, z: gz });
        const bz = proj({ x: bounds.maxX, y: floorY, z: gz });
        items.push({
          kind: "line",
          depth: (az.cz + bz.cz) / 2 - 2,
          a: az,
          b: bz,
          stroke: theme.border.subtle,
          width: 1,
          dashed: false,
        });
      }
    }
    const origin = proj({ x: bounds.minX, y: floorY, z: bounds.minZ });
    const xEnd = proj({ x: bounds.maxX, y: floorY, z: bounds.minZ });
    const yEnd = proj({ x: bounds.minX, y: bounds.maxY, z: bounds.minZ });
    const zEnd = proj({ x: bounds.minX, y: floorY, z: bounds.maxZ });
    for (const end of [xEnd, yEnd, zEnd]) {
      items.push({
        kind: "line",
        depth: (origin.cz + end.cz) / 2 - 1.5,
        a: origin,
        b: end,
        stroke: theme.border.strong,
        width: 1.5,
        dashed: false,
      });
    }
  }

  for (const bar of props.bars ?? []) {
    const w = bar.width ?? 0.6;
    const d = bar.depth ?? 0.6;
    const color = seriesColour(theme, bar.series ?? 0);
    const y0 = Math.min(0, bar.value);
    const h = Math.abs(bar.value);
    pushBox(items, bar.x - w / 2, y0, bar.z - d / 2, w, h, d, color, theme.bg.base, proj);
  }

  for (const box of props.boxes ?? []) {
    const color = seriesColour(theme, box.series ?? 0);
    pushBox(items, box.x, box.y, box.z, box.dx, box.dy, box.dz, color, theme.bg.base, proj);
  }

  for (const line of props.lines ?? []) {
    const a = proj({ x: line.from[0], y: line.from[1], z: line.from[2] });
    const b = proj({ x: line.to[0], y: line.to[1], z: line.to[2] });
    items.push({
      kind: "line",
      depth: (a.cz + b.cz) / 2,
      a,
      b,
      stroke: seriesColour(theme, line.series ?? 0),
      width: 2,
      dashed: line.dashed === true,
    });
  }

  for (const pt of props.points ?? []) {
    const p = proj({ x: pt.x, y: pt.y, z: pt.z });
    items.push({
      kind: "point",
      depth: p.cz,
      p,
      radius: pt.size ?? 5,
      fill: seriesColour(theme, pt.series ?? 0),
      stroke: theme.bg.base,
      ...(pt.label !== undefined ? { label: pt.label } : {}),
    });
  }

  items.sort((a, b) => a.depth - b.depth);

  for (const item of items) {
    if (item.kind === "face") {
      const [p0, p1, p2, p3] = item.pts;
      ctx.beginPath();
      ctx.moveTo(p0.sx, p0.sy);
      ctx.lineTo(p1.sx, p1.sy);
      ctx.lineTo(p2.sx, p2.sy);
      ctx.lineTo(p3.sx, p3.sy);
      ctx.closePath();
      ctx.fillStyle = item.fill;
      ctx.fill();
      ctx.strokeStyle = item.stroke;
      ctx.lineWidth = 0.8;
      ctx.stroke();
    } else if (item.kind === "line") {
      ctx.save();
      ctx.beginPath();
      if (item.dashed) ctx.setLineDash([4, 3]);
      ctx.moveTo(item.a.sx, item.a.sy);
      ctx.lineTo(item.b.sx, item.b.sy);
      ctx.strokeStyle = item.stroke;
      ctx.lineWidth = item.width;
      ctx.stroke();
      ctx.restore();
    } else {
      ctx.beginPath();
      ctx.arc(item.p.sx, item.p.sy, item.radius, 0, Math.PI * 2);
      ctx.fillStyle = item.fill;
      ctx.fill();
      ctx.strokeStyle = item.stroke;
      ctx.lineWidth = 1.5;
      ctx.stroke();
      if (item.label) {
        ctx.fillStyle = theme.text.secondary;
        ctx.font = `11px ${theme.font.family}`;
        ctx.fillText(item.label, item.p.sx + item.radius + 4, item.p.sy + 4);
      }
    }
  }

  if (axesOpt) {
    ctx.fillStyle = theme.text.tertiary;
    ctx.font = `11px ${theme.font.family}`;
    const labels: Array<[string | undefined, Vec3]> = [
      [axesOpt.x, { x: bounds.maxX, y: bounds.minY, z: bounds.minZ }],
      [axesOpt.y, { x: bounds.minX, y: bounds.maxY, z: bounds.minZ }],
      [axesOpt.z, { x: bounds.minX, y: bounds.minY, z: bounds.maxZ }],
    ];
    for (const [text, pos] of labels) {
      if (!text) continue;
      const p = proj(pos);
      ctx.fillText(text, p.sx + 4, p.sy - 4);
    }
  }
}

/** Interactive software-projected 3D viewport with drag orbit, scroll zoom, and reset. */
export function Scene3D(props: Scene3DProps): ReactNode {
  const theme = useCanvasTheme();
  const initialYaw = props.yaw ?? DEFAULT_YAW;
  const initialPitch = props.pitch ?? DEFAULT_PITCH;
  const initialZoom = props.zoom ?? DEFAULT_ZOOM;
  const [yaw, setYaw] = useState(initialYaw);
  const [pitch, setPitch] = useState(initialPitch);
  const [zoom, setZoom] = useState(initialZoom);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const dragRef = useRef<{
    pointerId: number;
    x: number;
    y: number;
    yaw: number;
    pitch: number;
  } | null>(null);
  const viewHeight = props.height ?? 320;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const width = canvas.clientWidth > 0 ? canvas.clientWidth : 640;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(viewHeight * dpr);
    ctx.save();
    ctx.scale(dpr, dpr);
    drawScene(ctx, width, viewHeight, props, yaw, pitch, zoom, theme);
    ctx.restore();
  }, [props, yaw, pitch, zoom, theme, viewHeight]);

  const reset = (): void => {
    setYaw(initialYaw);
    setPitch(initialPitch);
    setZoom(initialZoom);
  };

  const handlePointerDown = (event: PointerEvent<HTMLCanvasElement>): void => {
    if (event.button !== 0) return;
    dragRef.current = {
      pointerId: event.pointerId,
      x: event.clientX,
      y: event.clientY,
      yaw,
      pitch,
    };
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };

  const handlePointerMove = (event: PointerEvent<HTMLCanvasElement>): void => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    setYaw(drag.yaw + (event.clientX - drag.x) * 0.01);
    setPitch(clamp(drag.pitch + (event.clientY - drag.y) * 0.01, -1.25, 1.25));
  };

  const handlePointerUp = (event: PointerEvent<HTMLCanvasElement>): void => {
    if (dragRef.current?.pointerId === event.pointerId) {
      dragRef.current = null;
      event.currentTarget.releasePointerCapture?.(event.pointerId);
    }
  };

  const handleWheel = (event: WheelEvent<HTMLCanvasElement>): void => {
    event.preventDefault();
    setZoom((prev) => clamp(Number((prev * (event.deltaY < 0 ? 1.12 : 0.9)).toFixed(2)), 0.4, 3));
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLCanvasElement>): void => {
    if (event.key === "ArrowLeft") setYaw((prev) => prev - 0.15);
    else if (event.key === "ArrowRight") setYaw((prev) => prev + 0.15);
    else if (event.key === "ArrowUp") setPitch((prev) => clamp(prev + 0.12, -1.25, 1.25));
    else if (event.key === "ArrowDown") setPitch((prev) => clamp(prev - 0.12, -1.25, 1.25));
    else if (event.key === "+" || event.key === "=")
      setZoom((prev) => clamp(Number((prev * 1.2).toFixed(2)), 0.4, 3));
    else if (event.key === "-") setZoom((prev) => clamp(Number((prev * 0.85).toFixed(2)), 0.4, 3));
    else if (event.key === "0") reset();
  };

  const totalCount =
    (props.bars?.length ?? 0) +
    (props.boxes?.length ?? 0) +
    (props.points?.length ?? 0) +
    (props.lines?.length ?? 0);

  return (
    <div className="ac-card ac-scene3d" {...placed(props)}>
      <div className="ac-scene3d-toolbar">
        <span className="ac-meta">
          Drag to orbit · {totalCount} object{totalCount === 1 ? "" : "s"}
        </span>
        <div className="ac-scene3d-controls">
          <span className="ac-meta">{zoom.toFixed(1)}x</span>
          <button
            type="button"
            className="ac-button"
            aria-label="Zoom out 3D scene"
            onClick={() => setZoom((z) => clamp(Number((z * 0.85).toFixed(2)), 0.4, 3))}
          >
            -
          </button>
          <button
            type="button"
            className="ac-button"
            aria-label="Zoom in 3D scene"
            onClick={() => setZoom((z) => clamp(Number((z * 1.2).toFixed(2)), 0.4, 3))}
          >
            +
          </button>
          <button type="button" className="ac-button" aria-label="Reset 3D view" onClick={reset}>
            Reset
          </button>
        </div>
      </div>
      <canvas
        ref={canvasRef}
        className="ac-scene3d-canvas"
        style={{ height: viewHeight, borderColor: theme.border.subtle }}
        role="img"
        aria-label={props.caption ?? "3D scene"}
        tabIndex={0}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerCancel={handlePointerUp}
        onWheel={handleWheel}
        onKeyDown={handleKeyDown}
      />
      {props.caption && <div className="ac-meta">{props.caption}</div>}
    </div>
  );
}
