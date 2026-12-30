// Interactive geographic map: simplified vector continents, projected pins, curved routes, and
// pointer-drag pan/zoom with zero external dependencies.
import { type PointerEvent, type ReactNode, type WheelEvent, useRef, useState } from "react";
import { placed } from "./place";
import { type CanvasTheme, useCanvasTheme } from "./theme";

export type GeoTone = "grow" | "save" | "ink" | "danger";

export interface GeoBounds {
  minLat: number;
  maxLat: number;
  minLon: number;
  maxLon: number;
}

export type GeoRegion = "world" | "americas" | "europe" | "apac" | GeoBounds;

export interface GeoPin {
  id?: string;
  label: string;
  lat: number;
  lon: number;
  detail?: string;
  tone?: GeoTone;
  value?: string;
  size?: number;
}

export interface GeoRoute {
  from: [number, number];
  to: [number, number];
  label?: string;
  dashed?: boolean;
  tone?: GeoTone;
}

export interface GeoMapProps {
  pins?: GeoPin[];
  routes?: GeoRoute[];
  region?: GeoRegion;
  height?: number;
  caption?: string;
  zoomable?: boolean;
}

const MAP_W = 720;
const MAP_H = 360;
const MIN_LAT = -60;
const MAX_LAT = 84;
const MIN_ZOOM = 1;
const MAX_ZOOM = 8;

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function project(lat: number, lon: number): [number, number] {
  const clampedLat = clamp(lat, MIN_LAT, MAX_LAT);
  const clampedLon = clamp(lon, -180, 180);
  const x = ((clampedLon + 180) / 360) * MAP_W;
  const y = ((MAX_LAT - clampedLat) / (MAX_LAT - MIN_LAT)) * MAP_H;
  return [x, y];
}

// Simplified continental polygons in [lon, lat] degrees so no external map tiles are needed.
const CONTINENTS: ReadonlyArray<ReadonlyArray<readonly [number, number]>> = [
  // North & Central America
  [
    [-168, 66],
    [-162, 71],
    [-140, 70],
    [-125, 72],
    [-95, 74],
    [-80, 70],
    [-65, 62],
    [-55, 52],
    [-66, 44],
    [-75, 36],
    [-81, 25],
    [-83, 30],
    [-90, 29],
    [-97, 26],
    [-96, 19],
    [-87, 21],
    [-83, 10],
    [-78, 8],
    [-85, 11],
    [-93, 15],
    [-105, 20],
    [-112, 28],
    [-117, 32],
    [-124, 42],
    [-130, 54],
    [-150, 60],
    [-162, 56],
  ],
  // Greenland
  [
    [-55, 76],
    [-35, 82],
    [-18, 78],
    [-22, 70],
    [-42, 60],
    [-52, 65],
    [-58, 72],
  ],
  // South America
  [
    [-78, 9],
    [-70, 12],
    [-61, 10],
    [-50, 1],
    [-35, -6],
    [-38, -15],
    [-42, -23],
    [-50, -29],
    [-58, -38],
    [-66, -46],
    [-68, -54],
    [-74, -52],
    [-74, -40],
    [-71, -30],
    [-70, -18],
    [-81, -5],
    [-79, 2],
  ],
  // Europe (mainland)
  [
    [-9, 37],
    [-9, 43],
    [-2, 43],
    [-4, 48],
    [2, 51],
    [8, 54],
    [8, 58],
    [5, 61],
    [15, 69],
    [28, 71],
    [40, 67],
    [58, 69],
    [60, 56],
    [48, 46],
    [38, 45],
    [29, 41],
    [24, 38],
    [18, 40],
    [14, 45],
    [12, 41],
    [6, 43],
    [0, 39],
    [-5, 36],
  ],
  // UK & Ireland
  [
    [-6, 50],
    [-5, 58],
    [-2, 58],
    [1, 52],
  ],
  // Africa
  [
    [-17, 15],
    [-13, 28],
    [-6, 36],
    [10, 37],
    [15, 32],
    [32, 31],
    [40, 18],
    [43, 12],
    [51, 11],
    [44, 2],
    [40, -10],
    [35, -24],
    [28, -33],
    [18, -35],
    [14, -22],
    [12, -8],
    [9, 4],
    [-2, 5],
    [-12, 8],
  ],
  // Madagascar
  [
    [44, -25],
    [49, -13],
    [50, -19],
    [46, -25],
  ],
  // Asia
  [
    [28, 41],
    [36, 36],
    [35, 31],
    [42, 13],
    [54, 17],
    [59, 22],
    [52, 26],
    [62, 25],
    [68, 23],
    [77, 8],
    [82, 16],
    [90, 22],
    [97, 16],
    [103, 2],
    [109, 13],
    [108, 21],
    [120, 25],
    [122, 31],
    [120, 39],
    [129, 36],
    [135, 44],
    [142, 54],
    [160, 60],
    [176, 66],
    [155, 71],
    [115, 74],
    [78, 72],
    [60, 69],
    [60, 56],
    [48, 46],
    [38, 45],
  ],
  // Japan
  [
    [130, 32],
    [136, 34],
    [141, 38],
    [145, 44],
    [140, 42],
    [135, 36],
  ],
  // Indonesia / Maritime SE Asia
  [
    [96, 5],
    [106, -6],
    [115, -8],
    [118, 2],
    [108, 2],
  ],
  // Australia
  [
    [114, -22],
    [123, -16],
    [131, -12],
    [137, -13],
    [142, -11],
    [150, -22],
    [153, -29],
    [149, -37],
    [141, -38],
    [132, -32],
    [122, -34],
    [115, -34],
  ],
  // New Zealand
  [
    [167, -46],
    [174, -41],
    [178, -37],
    [173, -44],
  ],
];

const LAND_PATHS: readonly string[] = CONTINENTS.map((ring) =>
  ring
    .map(([lon, lat], idx) => {
      const [x, y] = project(lat, lon);
      return `${idx === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ")
    .concat(" Z"),
);

const REGION_BOUNDS: Record<"world" | "americas" | "europe" | "apac", GeoBounds> = {
  world: { minLat: MIN_LAT, maxLat: MAX_LAT, minLon: -180, maxLon: 180 },
  americas: { minLat: -56, maxLat: 74, minLon: -168, maxLon: -32 },
  europe: { minLat: 34, maxLat: 72, minLon: -14, maxLon: 44 },
  apac: { minLat: -48, maxLat: 62, minLon: 68, maxLon: 180 },
};

function baseViewBox(region: GeoRegion | undefined): {
  x: number;
  y: number;
  w: number;
  h: number;
} {
  const bounds =
    region === undefined
      ? REGION_BOUNDS.world
      : typeof region === "string"
        ? REGION_BOUNDS[region]
        : region;
  const [x1, y1] = project(bounds.maxLat, bounds.minLon);
  const [x2, y2] = project(bounds.minLat, bounds.maxLon);
  const w = Math.max(40, Math.abs(x2 - x1));
  const h = Math.max(30, Math.abs(y2 - y1));
  return { x: Math.min(x1, x2), y: Math.min(y1, y2), w, h };
}

function toneColor(theme: CanvasTheme, tone: GeoTone | undefined): string {
  switch (tone) {
    case "save":
      return theme.dataviz.categorical[1];
    case "ink":
      return theme.text.primary;
    case "danger":
      return theme.dataviz.negative;
    case "grow":
    case undefined:
      return theme.dataviz.categorical[0];
  }
}

function routePath(from: [number, number], to: [number, number]): string {
  const [x1, y1] = project(from[0], from[1]);
  const [x2, y2] = project(to[0], to[1]);
  const mx = (x1 + x2) / 2;
  const my = (y1 + y2) / 2;
  const dx = x2 - x1;
  const dy = y2 - y1;
  const dist = Math.hypot(dx, dy) || 1;
  const lift = Math.min(48, dist * 0.22);
  const cx = mx - (dy / dist) * lift;
  const cy = my + (dx / dist) * lift;
  return `M${x1.toFixed(1)},${y1.toFixed(1)} Q${cx.toFixed(1)},${cy.toFixed(1)} ${x2.toFixed(1)},${y2.toFixed(1)}`;
}

/** Interactive SVG world/regional map with vector landmasses, projected pins, and routes. */
export function GeoMap(props: GeoMapProps): ReactNode {
  const theme = useCanvasTheme();
  const base = baseViewBox(props.region);
  const zoomable = props.zoomable !== false;
  const [view, setView] = useState<{ zoom: number; x: number; y: number }>({
    zoom: 1,
    x: 0,
    y: 0,
  });
  const [selected, setSelected] = useState<number | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const dragRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    panX: number;
    panY: number;
  } | null>(null);

  const zoom = view.zoom;
  const vw = base.w / zoom;
  const vh = base.h / zoom;
  const vx = clamp(base.x + view.x, 0, Math.max(0, MAP_W - vw));
  const vy = clamp(base.y + view.y, 0, Math.max(0, MAP_H - vh));
  const pins = props.pins ?? [];
  const routes = props.routes ?? [];
  const selectedPin = selected !== null ? pins[selected] : undefined;

  const zoomBy = (factor: number): void => {
    if (!zoomable) return;
    setView((prev) => {
      const next = clamp(Number((prev.zoom * factor).toFixed(2)), MIN_ZOOM, MAX_ZOOM);
      if (next === prev.zoom) return prev;
      const oldW = base.w / prev.zoom;
      const oldH = base.h / prev.zoom;
      const newW = base.w / next;
      const newH = base.h / next;
      return {
        zoom: next,
        x: clamp(prev.x + (oldW - newW) / 2, -base.x, Math.max(-base.x, MAP_W - base.x - newW)),
        y: clamp(prev.y + (oldH - newH) / 2, -base.y, Math.max(-base.y, MAP_H - base.y - newH)),
      };
    });
  };

  const reset = (): void => {
    setView({ zoom: 1, x: 0, y: 0 });
  };

  const handlePointerDown = (event: PointerEvent<SVGSVGElement>): void => {
    if (!zoomable || event.button !== 0) return;
    if (event.target instanceof Element && event.target.closest("[data-pin]")) return;
    dragRef.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      panX: view.x,
      panY: view.y,
    };
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };

  const handlePointerMove = (event: PointerEvent<SVGSVGElement>): void => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    const box = svgRef.current?.getBoundingClientRect();
    const scaleX = box && box.width > 0 ? vw / box.width : 1;
    const scaleY = box && box.height > 0 ? vh / box.height : 1;
    const dx = (event.clientX - drag.startX) * scaleX;
    const dy = (event.clientY - drag.startY) * scaleY;
    setView((prev) => ({
      ...prev,
      x: clamp(drag.panX - dx, -base.x, Math.max(-base.x, MAP_W - base.x - vw)),
      y: clamp(drag.panY - dy, -base.y, Math.max(-base.y, MAP_H - base.y - vh)),
    }));
  };

  const handlePointerUp = (event: PointerEvent<SVGSVGElement>): void => {
    if (dragRef.current?.pointerId === event.pointerId) {
      dragRef.current = null;
      event.currentTarget.releasePointerCapture?.(event.pointerId);
    }
  };

  const handleWheel = (event: WheelEvent<SVGSVGElement>): void => {
    if (!zoomable) return;
    event.preventDefault();
    zoomBy(event.deltaY < 0 ? 1.25 : 0.8);
  };

  const pinScale = 1 / Math.sqrt(zoom);

  return (
    <div className="ac-card ac-map" {...placed(props)}>
      <div className="ac-map-toolbar">
        <span className="ac-meta">
          {pins.length > 0 ? `${pins.length} location${pins.length === 1 ? "" : "s"}` : "Map"}
          {routes.length > 0 ? ` · ${routes.length} route${routes.length === 1 ? "" : "s"}` : ""}
        </span>
        {zoomable && (
          <div className="ac-map-controls">
            <span className="ac-meta">{zoom.toFixed(1)}x</span>
            <button
              type="button"
              className="ac-button"
              aria-label="Zoom out map"
              onClick={() => zoomBy(0.8)}
              disabled={zoom <= MIN_ZOOM}
            >
              -
            </button>
            <button
              type="button"
              className="ac-button"
              aria-label="Zoom in map"
              onClick={() => zoomBy(1.25)}
              disabled={zoom >= MAX_ZOOM}
            >
              +
            </button>
            <button
              type="button"
              className="ac-button"
              aria-label="Reset map view"
              onClick={reset}
              disabled={zoom === 1 && view.x === 0 && view.y === 0}
            >
              Reset
            </button>
          </div>
        )}
      </div>
      <svg
        ref={svgRef}
        className="ac-map-svg"
        viewBox={`${vx.toFixed(2)} ${vy.toFixed(2)} ${vw.toFixed(2)} ${vh.toFixed(2)}`}
        style={{
          height: props.height ?? 280,
          background: theme.bg.base,
          borderColor: theme.border.default,
        }}
        role="img"
        aria-label="Geographic map"
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerCancel={handlePointerUp}
        onWheel={handleWheel}
      >
        {[-120, -60, 0, 60, 120].map((lon) => {
          const [gx] = project(0, lon);
          return (
            <line
              key={`lon-${lon}`}
              x1={gx}
              y1={0}
              x2={gx}
              y2={MAP_H}
              stroke={theme.border.subtle}
              strokeWidth={0.7 * pinScale}
            />
          );
        })}
        {[-30, 0, 30, 60].map((lat) => {
          const [, gy] = project(lat, 0);
          return (
            <line
              key={`lat-${lat}`}
              x1={0}
              y1={gy}
              x2={MAP_W}
              y2={gy}
              stroke={theme.border.subtle}
              strokeWidth={0.7 * pinScale}
            />
          );
        })}
        {LAND_PATHS.map((d, index) => (
          <path
            key={index}
            d={d}
            fill={theme.bg.subtle}
            stroke={theme.border.default}
            strokeWidth={0.8 * pinScale}
          />
        ))}
        {routes.map((route, index) => (
          <path
            key={`r-${index}`}
            d={routePath(route.from, route.to)}
            fill="none"
            stroke={toneColor(theme, route.tone)}
            strokeWidth={1.7 * pinScale}
            strokeDasharray={route.dashed ? `${4 * pinScale} ${3 * pinScale}` : undefined}
            strokeOpacity={0.85}
          >
            {route.label && <title>{route.label}</title>}
          </path>
        ))}
        {pins.map((pin, index) => {
          const [px, py] = project(pin.lat, pin.lon);
          const color = toneColor(theme, pin.tone);
          const isSelected = selected === index;
          const r = (pin.size ?? 5.5) * pinScale;
          return (
            <g
              key={pin.id ?? `${pin.label}-${index}`}
              data-pin={index}
              role="button"
              tabIndex={0}
              aria-label={`${pin.label}${pin.value ? `: ${pin.value}` : ""}`}
              aria-pressed={isSelected}
              onClick={() => setSelected(index)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  setSelected(index);
                }
              }}
              style={{ cursor: "pointer" }}
            >
              {isSelected && (
                <circle
                  cx={px}
                  cy={py}
                  r={r * 1.9}
                  fill="none"
                  stroke={theme.border.focus}
                  strokeWidth={1.5 * pinScale}
                />
              )}
              <circle
                cx={px}
                cy={py}
                r={r}
                fill={color}
                stroke={theme.bg.base}
                strokeWidth={1.4 * pinScale}
              >
                <title>{`${pin.label}${pin.value ? ` (${pin.value})` : ""}`}</title>
              </circle>
            </g>
          );
        })}
      </svg>
      {selectedPin ? (
        <div className="ac-map-detail" role="status">
          <span style={{ fontWeight: 600, color: theme.text.primary }}>{selectedPin.label}</span>
          {selectedPin.value && (
            <span style={{ color: theme.text.secondary }}>{selectedPin.value}</span>
          )}
          {selectedPin.detail && (
            <span style={{ color: theme.text.secondary }}>{selectedPin.detail}</span>
          )}
          <span className="ac-meta">
            {selectedPin.lat.toFixed(2)}, {selectedPin.lon.toFixed(2)}
          </span>
        </div>
      ) : (
        props.caption && <div className="ac-meta">{props.caption}</div>
      )}
    </div>
  );
}
