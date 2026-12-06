// Everything a view is told about where it is (MCP Apps, SEP-1865 "Host Context").
import { DESKTOP_VERSION } from "../../../shared/client-version";
import { viewTheme } from "./view-theme";

export const DISPLAY_MODES = ["inline", "fullscreen"] as const;
export type DisplayMode = (typeof DISPLAY_MODES)[number];

export const CARD_MOST = 420;
export const CARD_LEAST = 96;

export interface ViewBox {
  width: number;
  height: number;
}

export type ContainerDimensions =
  { width: number; maxHeight: number } | { width: number; height: number };

export function containerDimensions(mode: DisplayMode, box: ViewBox): ContainerDimensions {
  const width = Math.round(box.width);
  return mode === "inline"
    ? { width, maxHeight: CARD_MOST }
    : { width, height: Math.round(box.height) };
}

export interface ViewHostContext {
  theme: "light";
  displayMode: DisplayMode;
  availableDisplayModes: DisplayMode[];
  containerDimensions: ContainerDimensions;
  platform: "desktop";
  locale: string;
  timeZone: string;
  userAgent: string;
  deviceCapabilities: { touch: false; hover: true };
  safeAreaInsets: { top: 0; right: 0; bottom: 0; left: 0 };
  styles: { variables: Record<string, string> };
}

export function hostContext(
  mode: DisplayMode,
  box: ViewBox,
  variables: Record<string, string> = viewTheme(),
): ViewHostContext {
  return {
    theme: "light",
    displayMode: mode,
    availableDisplayModes: [...DISPLAY_MODES],
    containerDimensions: containerDimensions(mode, box),
    platform: "desktop",
    locale: navigator.language,
    timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    userAgent: `atlas-desktop/${DESKTOP_VERSION}`,
    deviceCapabilities: { touch: false, hover: true },
    safeAreaInsets: { top: 0, right: 0, bottom: 0, left: 0 },
    styles: { variables },
  };
}

/** What changed since the view was last told: only the parts that moved; null when none did. */
export function contextChange(
  was: { mode: DisplayMode; box: ViewBox },
  now: { mode: DisplayMode; box: ViewBox },
): Partial<Pick<ViewHostContext, "displayMode" | "containerDimensions">> | null {
  const before = containerDimensions(was.mode, was.box);
  const after = containerDimensions(now.mode, now.box);
  const change: Partial<Pick<ViewHostContext, "displayMode" | "containerDimensions">> = {};
  if (was.mode !== now.mode) change.displayMode = now.mode;
  if (JSON.stringify(before) !== JSON.stringify(after)) change.containerDimensions = after;
  return Object.keys(change).length > 0 ? change : null;
}
