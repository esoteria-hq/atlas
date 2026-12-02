// The kit's two themes, the app's paper and ink in light and dark, and the hook a Canvas reads
// them through for a visual of its own. Every block styles itself from the CSS variables
// `styles.ts` sets from these, so a Canvas never names a colour.
import { createContext, useContext } from "react";

export interface CanvasPalette {
  bg: { base: string; subtle: string; elevated: string };
  text: {
    primary: string;
    secondary: string;
    tertiary: string;
    onColor: string;
    accent: string;
    success: string;
    warning: string;
    danger: string;
  };
  fill: {
    hover: string;
    accent: string;
    accentSubtle: string;
    successSubtle: string;
    warningSubtle: string;
    dangerSubtle: string;
  };
  border: { subtle: string; default: string; strong: string; focus: string };
}

export interface CanvasDataViz {
  /** Series hues in order; a fourth series and on is `other`. */
  categorical: [string, string, string];
  other: string;
  negative: string;
  /** The marks of one series a chart doesn't emphasise. */
  singleSeriesRest: string;
  /** Appended to a series hue for the area under its line, and a funnel's band. */
  areaAlpha: string;
  bandAlpha: string;
  sequential: string[];
  diverging: string[];
}

export interface CanvasTheme extends CanvasPalette {
  kind: "light" | "dark";
  font: { family: string; mono: string };
  radius: { sm: 4; md: 8; lg: 12; full: 9999 };
  dataviz: CanvasDataViz;
}

const FONT = {
  family: '"Plus Jakarta Sans", system-ui, -apple-system, "Segoe UI", sans-serif',
  mono: 'ui-monospace, "SF Mono", Menlo, Consolas, monospace',
};
const RADIUS = { sm: 4, md: 8, lg: 12, full: 9999 } as const;

export const LIGHT: CanvasTheme = {
  kind: "light",
  bg: { base: "#ffffff", subtle: "#f3f2f4", elevated: "#ffffff" },
  text: {
    primary: "#121117",
    secondary: "#55525e",
    tertiary: "#8e8b97",
    onColor: "#ffffff",
    accent: "#2440ff",
    success: "#1d7a46",
    warning: "#9a5b00",
    danger: "#b4361f",
  },
  fill: {
    hover: "rgba(18, 17, 23, 0.05)",
    accent: "#2440ff",
    accentSubtle: "rgba(36, 64, 255, 0.07)",
    successSubtle: "rgba(29, 122, 70, 0.09)",
    warningSubtle: "rgba(154, 91, 0, 0.09)",
    dangerSubtle: "rgba(180, 54, 31, 0.08)",
  },
  border: {
    subtle: "rgba(18, 17, 23, 0.08)",
    default: "rgba(18, 17, 23, 0.12)",
    strong: "rgba(18, 17, 23, 0.24)",
    focus: "#2440ff",
  },
  font: FONT,
  radius: RADIUS,
  dataviz: {
    categorical: ["#2440ff", "#5b2a63", "#1d8a8a"],
    other: "#b9b7c0",
    negative: "#b4361f",
    singleSeriesRest: "#d6d4dc",
    areaAlpha: "26",
    bandAlpha: "14",
    sequential: ["#e9ecff", "#b7c1ff", "#7b8cff", "#4560ff", "#2440ff", "#1427b8"],
    diverging: ["#b4361f", "#e2907f", "#f0eeef", "#8e9cff", "#2440ff"],
  },
};

export const DARK: CanvasTheme = {
  kind: "dark",
  bg: { base: "#16151b", subtle: "#1f1e25", elevated: "#24232b" },
  text: {
    primary: "#f3f2f4",
    secondary: "#b5b2bd",
    tertiary: "#8e8b97",
    onColor: "#ffffff",
    accent: "#8c9bff",
    success: "#5fcf8f",
    warning: "#f0b357",
    danger: "#ff8a73",
  },
  fill: {
    hover: "rgba(243, 242, 244, 0.06)",
    accent: "#4a63ff",
    accentSubtle: "rgba(140, 155, 255, 0.12)",
    successSubtle: "rgba(95, 207, 143, 0.12)",
    warningSubtle: "rgba(240, 179, 87, 0.12)",
    dangerSubtle: "rgba(255, 138, 115, 0.12)",
  },
  border: {
    subtle: "rgba(243, 242, 244, 0.08)",
    default: "rgba(243, 242, 244, 0.14)",
    strong: "rgba(243, 242, 244, 0.28)",
    focus: "#8c9bff",
  },
  font: FONT,
  radius: RADIUS,
  dataviz: {
    categorical: ["#8c9bff", "#c58bd0", "#5cc8c8"],
    other: "#5d5b66",
    negative: "#ff8a73",
    singleSeriesRest: "#3a3942",
    areaAlpha: "33",
    bandAlpha: "1f",
    sequential: ["#22243a", "#2c3570", "#3a4bb0", "#5468f0", "#8c9bff", "#c3cbff"],
    diverging: ["#ff8a73", "#9c5548", "#2a2930", "#4f5db8", "#8c9bff"],
  },
};

export const ThemeContext = createContext<CanvasTheme>(LIGHT);

/** The theme the Canvas is shown in, for a visual a block doesn't draw. */
export function useCanvasTheme(): CanvasTheme {
  return useContext(ThemeContext);
}

/** The hue of the `index`th series: three hues, then gray. */
export function seriesColour(theme: CanvasTheme, index: number): string {
  return theme.dataviz.categorical[index] ?? theme.dataviz.other;
}
