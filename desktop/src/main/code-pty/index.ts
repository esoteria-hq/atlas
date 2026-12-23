// Electron IPC registration for window.atlas.codePty interactive PTY terminals.
import type { WebContents } from "electron";
import { codePtyEdge } from "../../preload/edges/code-pty";
import { answer, tell } from "../answer";
import { CodePtyManager } from "./manager";

export interface CodePtyRuntime {
  /** Synchronously terminates every live PTY process tree on app quit. */
  killAllNow(): void;
}

/** Registers main-process IPC handlers for Atlas Code's embedded interactive PTY terminals. */
export function answerCodePty(): CodePtyRuntime {
  const owners = new Map<number, WebContents>();
  const watched = new Set<number>();

  const manager = new CodePtyManager({
    onData: (ownerId, event) => {
      const contents = owners.get(ownerId);
      if (contents && !contents.isDestroyed()) {
        tell(contents, codePtyEdge.part.onData, event);
      }
    },
    onExit: (ownerId, event) => {
      const contents = owners.get(ownerId);
      if (contents && !contents.isDestroyed()) {
        tell(contents, codePtyEdge.part.onExit, event);
      }
    },
  });

  const watchOwner = (contents: WebContents) => {
    const id = contents.id;
    owners.set(id, contents);
    if (watched.has(id)) return;
    watched.add(id);
    contents.once("destroyed", () => {
      owners.delete(id);
      watched.delete(id);
      void manager.killOwner(id);
    });
    contents.on("render-process-gone", () => {
      void manager.killOwner(id);
    });
    contents.on("did-start-navigation", (_event, _url, isInPlace, isMainFrame) => {
      if (isMainFrame && !isInPlace) {
        void manager.killOwner(id);
      }
    });
  };

  answer(codePtyEdge, {
    create: (event, params) => {
      watchOwner(event.sender);
      return manager.create(event.sender.id, params);
    },
    write: (event, ptyId, data) => {
      manager.write(event.sender.id, ptyId, data);
    },
    resize: (event, ptyId, cols, rows) => {
      manager.resize(event.sender.id, ptyId, cols, rows);
    },
    kill: (event, ptyId) => manager.kill(event.sender.id, ptyId),
  });

  return {
    killAllNow: () => manager.killAllNow(),
  };
}
