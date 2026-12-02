// window.atlas.updates: where this app stands against the newest build, and saving the window's
// drafts before an update or a quit. Main answers in main/update-runtime.ts (`startUpdates`) and
// main/draft-runtime.ts (`startDrafts`).
import type { UpdateState } from "../bridge";
import { custom, edge, event, invoke, send } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    updates: {
      /** Where this app stands now. */
      state(): Promise<UpdateState>;
      check(): Promise<void>;
      onPrepare(listener: (id: string) => void): () => void;
      prepared(id: string, error: string | null): void;
      /** Each new answer main has; returns the unsubscribe. */
      onState(listener: (state: UpdateState) => void): () => void;
      /** Installs the newer build and restarts Atlas: null once that is under way, else why not. */
      install(): Promise<string | null>;
    };
  }
}

const prepare = event<(id: string) => void>("atlas:update-prepare");
/** The page heard main's ask to save its drafts and is saving. */
const preparing = send<(id: string) => void>("atlas:update-preparing", 1);
const prepared = send<(id: string, error: string | null) => void>("atlas:update-prepared", 2);

export const updatesEdge = edge(
  "updates",
  {
    state: invoke("atlas:update-state"),
    check: invoke("atlas:update-check"),
    // Main asks the page to save its drafts before a quit or an update (main/draft-runtime.ts).
    // With no listener, the page's script never ran or is loading again, so nothing unsaved lives
    // here and the answer is at once; with one, main hears at once that a working page is saving,
    // so a page that says nothing is one whose thread is hung or gone, and a quit doesn't wait on
    // it.
    onPrepare: custom((pipe) => {
      const savers = new Set<(id: string) => void>();
      pipe.on(prepare, (id) => {
        if (savers.size === 0) {
          pipe.send(prepared, id, null);
          return;
        }
        pipe.send(preparing, id);
        for (const saver of savers) saver(id);
      });
      return (listener: (id: string) => void) => {
        savers.add(listener);
        return () => {
          savers.delete(listener);
        };
      };
    }),
    prepared,
    onState: event("atlas:update-state"),
    install: invoke("atlas:update-install"),
  },
  { prepare, preparing },
);
