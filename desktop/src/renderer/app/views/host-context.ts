// Everything a view is told about where it is (FIX-SPEC-R6 S27; SEP-1865, "Host Context in
// McpUiInitializeResult"): sent whole in the `ui/initialize` answer, and in part with
// `ui/notifications/host-context-changed` when its box or its mode changes. No font is handed
// over (`styles.css.fonts` is never sent): a view sets its own face from `--font-sans`.
import { DESKTOP_VERSION } from "../../../shared/client-version";
import { viewTheme } from "./view-theme";

/** The modes Atlas can show a view in: a card in the chat, or beside it (S29). Never `pip`. */
export const DISPLAY_MODES = ["inline", "fullscreen"] as const;
export type DisplayMode = (typeof DISPLAY_MODES)[number];

/** The tallest a view's card grows; a taller view scrolls inside its own frame (S28). */
export const CARD_MOST = 420;
/** The least a view's card is. */
export const CARD_LEAST = 96;

/** The view's slot, as the window measures it now. */
export interface ViewBox {
  width: number;
  height: number;
}

export type ContainerDimensions =
  { width: number; maxHeight: number } | { width: number; height: number };

/** In a card a view sets its own height up to the cap; beside, it fills the slot. */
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

/** The whole context, for the `ui/initialize` answer. The main window is light only. */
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

/** What changed since the view was last told, for `host-context-changed`: only the parts that
 * moved, or null when nothing did. */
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
