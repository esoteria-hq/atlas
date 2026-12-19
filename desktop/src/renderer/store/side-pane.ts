// The side pane beside a session's chat: what it shows, each session's switcher, and its width.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { holdKept } from "./kept";

const WIDTH_KEY = "atlas.sidePane.width";

/** Holds what this owner keeps across Sign out's emptying of the storage (store/sign-out.ts). */
export const holdSidePaneWidth = () => holdKept([WIDTH_KEY]);

function storedWidth(): number | null {
  try {
    const width = Number(localStorage.getItem(WIDTH_KEY));
    return width > 0 ? width : null;
  } catch {
    return null;
  }
}
import { createContext, use } from "react";

export interface PaneFile {
  kind: "file";
  id: string;
  name: string;
}
export interface PaneScreen {
  kind: "screen";
  id: "screen";
}
export interface PaneCodingJob {
  kind: "coding_job";
  id: string;
  name: string;
  jobId: string;
}
interface PaneChatFiles {
  kind: "chat_files";
  id: "chat_files";
}
interface PaneTeammateDetails {
  kind: "teammate_details";
  id: "teammate_details";
}
export type CodeWorkspaceTab = "changes" | "terminal" | "browser";

interface PaneCodeWorkspace {
  kind: "code_workspace";
  id: string;
  name: string;
  sessionId: string;
  tab: CodeWorkspaceTab;
}
export type PaneItem =
  | PaneFile
  | PaneScreen
  | PaneView
  | PaneCodingJob
  | PaneChatFiles
  | PaneTeammateDetails
  | PaneCodeWorkspace;
export interface PaneView {
  kind: "view";
  id: string;
  name: string;
}

export const viewItem = (card: { id: string; server: string }): PaneView => ({
  kind: "view",
  id: card.id,
  name: card.server,
});

export const fileItem = (file: { id: string; name: string }): PaneFile => ({
  kind: "file",
  id: file.id,
  name: file.name,
});

export const codingJobItem = (job: { id: string; title: string }): PaneCodingJob => ({
  kind: "coding_job",
  id: `coding-job:${job.id}`,
  name: job.title,
  jobId: job.id,
});

const CODE_TAB_NAME: Record<CodeWorkspaceTab, string> = {
  changes: "Changes",
  terminal: "Terminal",
  browser: "Browser",
};

export const codeWorkspaceItem = (
  sessionId: string,
  tab: CodeWorkspaceTab = "changes",
): PaneCodeWorkspace => ({
  kind: "code_workspace",
  id: `code-workspace:${sessionId}`,
  name: CODE_TAB_NAME[tab],
  sessionId,
  tab,
});

export const SCREEN_ITEM: PaneScreen = { kind: "screen", id: "screen" };
export const CHAT_FILES_ITEM: PaneChatFiles = { kind: "chat_files", id: "chat_files" };
export const TEAMMATE_DETAILS_ITEM: PaneTeammateDetails = {
  kind: "teammate_details",
  id: "teammate_details",
};

export interface SessionPane {
  showing: PaneItem | null;
  /** The last active item opened in this session so reopening restores it. */
  lastShowing?: PaneItem | null;
  /** The last Code workspace tab opened in this session so reopening restores it. */
  lastCodeTab?: CodeWorkspaceTab;
  /** What the user opened in this session, in the order first opened. */
  opened: PaneItem[];
  /** The user put the pane away in this session. */
  closed: boolean;
  /** The pane fills the page, the chat hidden. */
  expanded: boolean;
}

export interface SidePaneState {
  bySession: Readonly<Record<string, SessionPane>>;
}

const NONE: SessionPane = { showing: null, opened: [], closed: false, expanded: false };

const keyOf = (sessionId: string | null) => sessionId ?? "";

export const sameItem = (a: PaneItem | null, b: PaneItem) => a !== null && a.id === b.id;

export interface SidePane {
  $pane: ReturnType<typeof atom<SidePaneState>>;
  of(state: SidePaneState, sessionId: string | null): SessionPane;
  /** Shows `item`, adding it to the session's switcher. */
  open(sessionId: string | null, item: PaneItem): void;
  /** Shows `item` only if the pane is empty and the user hasn't closed it in this session. */
  offer(sessionId: string | null, item: PaneItem): void;
  /** Shows `item` in place of the file the pane shows when that is another version of it (the
   * same name, as Atlas writes a file again under its name): Atlas sent a newer version of what
   * the user is reading. The switcher's line for it turns to `item`. */
  follow(sessionId: string | null, item: PaneFile): void;
  close(sessionId: string | null): void;
  /** A newer view of the same kind takes the older one's place and its line in the switcher. */
  replace(sessionId: string | null, older: string, newer: PaneItem): void;
  toggleExpanded(sessionId: string | null): void;
  /** The pane's width in pixels, as the user dragged it; null for half the page. */
  $width: ReturnType<typeof atom<number | null>>;
  setWidth(width: number): void;
  resetWidth(): void;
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
      lastShowing: item,
      ...(item.kind === "code_workspace" ? { lastCodeTab: item.tab } : {}),
      opened: pane.opened.some((each) => sameItem(each, item))
        ? pane.opened.map((each) => (sameItem(each, item) ? item : each))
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
    resetWidth() {
      $width.set(null);
      try {
        localStorage.removeItem(WIDTH_KEY);
      } catch {
        // Storage refused: resetting in memory still restores the default split.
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

export function usePaneShowing(sessionId: string | null): boolean {
  const pane = useSidePane();
  const state = useStore(pane.$pane);
  return pane.of(state, sessionId).showing !== null;
}
