// The kit's two themes, the app's paper and ink, and the hook a Canvas reads them through.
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
  family: '"Hanken Grotesk", system-ui, -apple-system, "Segoe UI", sans-serif',
  mono: 'ui-monospace, "SF Mono", Menlo, Consolas, monospace',
};
const RADIUS = { sm: 4, md: 8, lg: 12, full: 9999 } as const;

export const LIGHT: CanvasTheme = {
  kind: "light",
  bg: { base: "#ffffff", subtle: "#f3f2f4", elevated: "#ffffff" },
  text: {
    primary: "#121117",
    secondary: "#3f3d46",
    tertiary: "#65626d",
    onColor: "#ffffff",
    accent: "#121117",
    success: "#121117",
    warning: "#3f3d46",
    danger: "#b4361f",
  },
  fill: {
    hover: "rgba(18, 17, 23, 0.05)",
    accent: "#121117",
    accentSubtle: "rgba(104, 196, 255, 0.08)",
    successSubtle: "#f3f2f4",
    warningSubtle: "#edebf0",
    dangerSubtle: "rgba(180, 54, 31, 0.08)",
  },
  border: {
    subtle: "rgba(18, 17, 23, 0.08)",
    default: "rgba(18, 17, 23, 0.12)",
    strong: "rgba(18, 17, 23, 0.24)",
    focus: "#121117",
  },
  font: FONT,
  radius: RADIUS,
  dataviz: {
    categorical: ["#68c4ff", "#ff8a3d", "#5b2a63"],
    other: "#8f8b99",
    negative: "#b4361f",
    singleSeriesRest: "#e2e0e6",
    areaAlpha: "26",
    bandAlpha: "14",
    sequential: ["#edf7ff", "#c7e7ff", "#98d5ff", "#68c4ff", "#3c9fe0", "#121117"],
    diverging: ["#b4361f", "#ff8a3d", "#edebf0", "#98d5ff", "#68c4ff"],
  },
};

export const DARK: CanvasTheme = {
  kind: "dark",
  bg: { base: "#121117", subtle: "#181720", elevated: "#272531" },
  text: {
    primary: "#edebf0",
    secondary: "#c9c6d0",
    tertiary: "#a4a1ad",
    onColor: "#121117",
    accent: "#edebf0",
    success: "#edebf0",
    warning: "#c9c6d0",
    danger: "#ff5a44",
  },
  fill: {
    hover: "rgba(237, 235, 240, 0.06)",
    accent: "#edebf0",
    accentSubtle: "rgba(104, 196, 255, 0.12)",
    successSubtle: "#272531",
    warningSubtle: "#272531",
    dangerSubtle: "rgba(255, 90, 68, 0.14)",
  },
  border: {
    subtle: "rgba(237, 235, 240, 0.08)",
    default: "rgba(237, 235, 240, 0.14)",
    strong: "rgba(237, 235, 240, 0.28)",
    focus: "#68c4ff",
  },
  font: FONT,
  radius: RADIUS,
  dataviz: {
    categorical: ["#68c4ff", "#ff8a3d", "#a970b6"],
    other: "#65626d",
    negative: "#ff5a44",
    singleSeriesRest: "#272531",
    areaAlpha: "33",
    bandAlpha: "1f",
    sequential: ["#181720", "#1d3042", "#265578", "#3c9fe0", "#68c4ff", "#c7e7ff"],
    diverging: ["#ff5a44", "#ff8a3d", "#272531", "#3c9fe0", "#68c4ff"],
  },
};

export const ThemeContext = createContext<CanvasTheme>(LIGHT);

export function useCanvasTheme(): CanvasTheme {
  return useContext(ThemeContext);
}

/** The hue of the `index`th series: three hues, then gray. */
export function seriesColour(theme: CanvasTheme, index: number): string {
  return theme.dataviz.categorical[index] ?? theme.dataviz.other;
}
