// The side pane beside a session's chat: which item it shows (a published file's preview, the
// Screen, a connected app's view, or a coding job's work), the items the user opened in each session (its switcher),
// whether the user closed it there (nothing opens it by itself again in that session until they
// open something), and
// whether it fills the page there. A file it shows gives way to a newer version of it Atlas sends
// (`follow`). Kept in memory for the window's life, per session; the width
// the rep drags it to is one for every session, kept on this computer.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";

const WIDTH_KEY = "atlas.sidePane.width";

/** The width the rep dragged the pane to, kept on this computer; null until they do. */
function storedWidth(): number | null {
  try {
    const width = Number(localStorage.getItem(WIDTH_KEY));
    return width > 0 ? width : null;
  } catch {
    return null;
  }
}
import { createContext, use } from "react";

/** One thing the pane can show. */
export interface PaneFile {
  kind: "file";
  id: string;
  name: string;
}
export interface PaneScreen {
  kind: "screen";
  id: "screen";
  name: "Cloud computer";
}
/** A coding job's own work as it goes (`app/cards/CodingJobView.tsx`), the card's Open. */
export interface PaneCodingJob {
  kind: "coding_job";
  id: string;
  name: string;
  jobId: string;
}
export type PaneItem = PaneFile | PaneScreen | PaneView | PaneCodingJob;
/** A connected app's view, moved beside the chat with its live frame (FIX-SPEC-R6 S29). */
export interface PaneView {
  kind: "view";
  /** The card's id. */
  id: string;
  /** The connection's name. */
  name: string;
}

/** A view's card, as the pane shows it. */
export const viewItem = (card: { id: string; server: string }): PaneView => ({
  kind: "view",
  id: card.id,
  name: card.server,
});

/** A published file, as the pane shows it. */
export const fileItem = (file: { id: string; name: string }): PaneFile => ({
  kind: "file",
  id: file.id,
  name: file.name,
});

/** A coding job's work, as the pane shows it, named by its title. */
export const codingJobItem = (job: { id: string; title: string }): PaneCodingJob => ({
  kind: "coding_job",
  id: `coding-job:${job.id}`,
  name: job.title,
  jobId: job.id,
});

/** The Screen, as the pane shows it. */
export const SCREEN_ITEM: PaneScreen = { kind: "screen", id: "screen", name: "Cloud computer" };

export interface SessionPane {
  showing: PaneItem | null;
  /** What the rep opened in this session, in the order first opened. */
  opened: PaneItem[];
  /** The rep put the pane away in this session. */
  closed: boolean;
  /** The pane fills the page, the chat hidden. */
  expanded: boolean;
}

export interface SidePaneState {
  bySession: Readonly<Record<string, SessionPane>>;
}

const NONE: SessionPane = { showing: null, opened: [], closed: false, expanded: false };

/** A session not started yet has no id; its pane is kept under "". */
const keyOf = (sessionId: string | null) => sessionId ?? "";

export const sameItem = (a: PaneItem | null, b: PaneItem) => a !== null && a.id === b.id;

export interface SidePane {
  $pane: ReturnType<typeof atom<SidePaneState>>;
  of(state: SidePaneState, sessionId: string | null): SessionPane;
  /** Shows `item`, adding it to the session's switcher. */
  open(sessionId: string | null, item: PaneItem): void;
  /** Shows `item` only if the pane is empty and the rep hasn't closed it in this session. */
  offer(sessionId: string | null, item: PaneItem): void;
  /** Removes an unavailable item without treating it as a user closing the pane. */
  forget(sessionId: string | null, item: PaneItem): void;
  /** Shows `item` in place of the file the pane shows when that is another version of it (the
   * same name, as Atlas writes a file again under its name): Atlas sent a newer version of what
   * the user is reading. The switcher's line for it turns to `item`. */
  follow(sessionId: string | null, item: PaneFile): void;
  /** The rep put the pane away. */
  close(sessionId: string | null): void;
  /** A newer view of the same kind takes the older one's place, beside if it was beside, and its
   * line in the switcher (S29). */
  replace(sessionId: string | null, older: string, newer: PaneItem): void;
  toggleExpanded(sessionId: string | null): void;
  /** The pane's width in pixels, as the rep dragged it; null for half the page. */
  $width: ReturnType<typeof atom<number | null>>;
  setWidth(width: number): void;
}

export function createSidePane(): SidePane {
  const $pane = atom<SidePaneState>({ bySession: {} });
  const $width = atom<number | null>(storedWidth());
  const of = (state: SidePaneState, sessionId: string | null) =>
    state.bySession[keyOf(sessionId)] ?? NONE;
  const change = (sessionId: string | null, next: (pane: SessionPane) => SessionPane) => {
    const state = $pane.get();
    const pane = next(of(state, sessionId));
    $pane.set({
      bySession: {
        ...state.bySession,
        [keyOf(sessionId)]: { ...pane, expanded: pane.showing ? pane.expanded : false },
      },
    });
  };
  const open = (sessionId: string | null, item: PaneItem) =>
    change(sessionId, (pane) => ({
      ...pane,
      showing: item,
      opened: pane.opened.some((each) => sameItem(each, item))
        ? pane.opened
        : [...pane.opened, item],
      closed: false,
    }));
  return {
    $pane,
    of,
    open,
    offer(sessionId, item) {
      const pane = of($pane.get(), sessionId);
      if (!pane.showing && !pane.closed) open(sessionId, item);
    },
    forget(sessionId, item) {
      const pane = of($pane.get(), sessionId);
      if (!pane.opened.some((each) => sameItem(each, item))) return;
      change(sessionId, (current) => ({
        ...current,
        showing: sameItem(current.showing, item) ? null : current.showing,
        opened: current.opened.filter((each) => !sameItem(each, item)),
      }));
    },
    follow(sessionId, item) {
      const shown = of($pane.get(), sessionId).showing;
      if (shown?.kind !== "file" || shown.name !== item.name || shown.id === item.id) return;
      change(sessionId, (pane) => ({
        ...pane,
        showing: item,
        opened: pane.opened
          .filter((each) => !sameItem(each, item))
          .map((each) => (sameItem(each, shown) ? item : each)),
      }));
    },
    replace(sessionId, older, newer) {
      change(sessionId, (pane) => ({
        ...pane,
        showing: pane.showing?.id === older ? newer : pane.showing,
        opened: pane.opened
          .filter((each) => each.id !== newer.id)
          .map((each) => (each.id === older ? newer : each)),
      }));
    },
    close: (sessionId) => change(sessionId, (pane) => ({ ...pane, showing: null, closed: true })),
    toggleExpanded: (sessionId) =>
      change(sessionId, (pane) => ({ ...pane, expanded: !pane.expanded })),
    $width,
    setWidth(width) {
      $width.set(width);
      try {
        localStorage.setItem(WIDTH_KEY, String(width));
      } catch {
        // A convenience only: without storage the width lasts until the window closes.
      }
    },
  };
}

export const SidePaneContext = createContext<SidePane | null>(null);

export function useSidePane(): SidePane {
  const pane = use(SidePaneContext);
  if (!pane) throw new Error("useSidePane outside the main window");
  return pane;
}

/** Whether the pane shows something beside session `sessionId`'s chat now. */
export function usePaneShowing(sessionId: string | null): boolean {
  const pane = useSidePane();
  const state = useStore(pane.$pane);
  return pane.of(state, sessionId).showing !== null;
}
