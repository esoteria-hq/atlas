// window.atlas.menu and .dock: the Mac's menu bar and the Dock's badge. Main answers in
// main/app-menu.ts (`startMenuBar`).
import type { GoItem, MenuCommand } from "../bridge";
import { edge, event, send } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** The Mac's menu bar (main/app-menu.ts). */
    /** Absent in the website (web/bridge.ts), which has no menu bar: the window reads ⌘Z itself. */
    menu?: {
      /** Each command chosen in the menu bar or pressed as its key; returns the unsubscribe. "undo"
       * and "redo" come only while setUndo named something: the window undoes the field being typed
       * in first, when one has focus. */
      onCommand(listener: (command: MenuCommand) => void): () => void;
      /** What Undo and Redo would undo and redo now, by the action's name ("Disconnect Gmail" reads
       * "Undo Disconnect Gmail"); null leaves the menu's own Undo or Redo, for typing. */
      setUndo(undoLabel: string | null, redoLabel: string | null): void;
      /** Whether Back and Forward have somewhere to go now, so the menu dims them when not (R68). */
      setNav(back: boolean, forward: boolean): void;
      /** The rail's pages the View menu lists, each with its fixed digit key (S3): the window's own
       * list, so the rail and the menu cannot disagree. A page that is not drawn is not given, and
       * its key does nothing. */
      setGo(items: readonly GoItem[]): void;
    };
    /** The Dock's icon. */
    dock: {
      /** How many things need the user now (Needs you's Now); 0 clears the badge. */
      setBadge(count: number): void;
    };
  }
}

export const menuEdge = edge("menu", {
  onCommand: event("menu:command"),
  setUndo: send("menu:set-undo", 2),
  setNav: send("menu:set-nav", 2),
  setGo: send("menu:set-go", 1),
});

export const dockEdge = edge("dock", {
  setBadge: send("dock:badge", 1),
});
