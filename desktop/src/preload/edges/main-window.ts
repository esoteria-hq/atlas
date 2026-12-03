// window.atlas.mainWindow and .views: the main window itself, and a connected app's view in it.
// Main answers in main/windows.ts (`answerMainWindow`) and main/startup-window.ts, and tells it
// from main/windows.ts and main/view-keys.ts.
import type { MainWindowPage } from "../bridge";
import { edge, event, invoke, send } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** The main window itself. */
    mainWindow: {
      /** Consume the last tray page request, including one made before the window loaded. */
      takeNavigation(): Promise<MainWindowPage | null>;
      onNavigate(listener: () => void): () => void;
      /** Whether it is in full screen now. */
      isFullScreen(): Promise<boolean>;
      /** Each move into (true) or out of (false) full screen; returns the unsubscribe. */
      onFullScreen(listener: (fullScreen: boolean) => void): () => void;
      /** Whether it is shown now: on screen, not hidden or minimised. Main says it, since the window
       * doesn't throttle in the background (`backgroundThrottling: false`), which keeps the page's
       * own visibility `visible` whatever the window is. */
      isShown(): Promise<boolean>;
      /** Each time it is shown (true), or hidden or minimised (false); returns the unsubscribe. */
      onShown(listener: (shown: boolean) => void): () => void;
      /** The window has mounted: main counts this launch as started (main/startup-recovery.ts).
       * Absent in the website, which has no launch to count. */
      started?(): void;
      /** The chat open in the window now, null when none is: an error the desktop logs joins that
       * chat's Trace (main/beats.ts `beatErrors`). Absent in the website, which logs nothing. */
      openChat?(sessionId: string | null): void;
      /** Each announcement main makes for a screen reader where the helper can't (Windows), for
       * the window's live region (main/announcer.ts); returns the unsubscribe. Absent in the
       * website. */
      onAnnounce?(listener: (words: string) => void): () => void;
    };
    /** A connected app's view in the main window (S31, main/view-keys.ts). Absent in the website,
     * which seals no frame. */
    views?: {
      /** Main heard Escape twice inside a view's frame and kept the second: focus comes out onto
       * the view's card or the pane's body. Returns the unsubscribe. */
      onOut(listener: () => void): () => void;
    };
  }
}

export const mainWindowEdge = edge("mainWindow", {
  takeNavigation: invoke("main-window:take-navigation"),
  onNavigate: event("main-window:navigate"),
  isFullScreen: invoke("main-window:is-full-screen"),
  onFullScreen: event("main-window:full-screen"),
  isShown: invoke("main-window:is-shown"),
  onShown: event("main-window:shown"),
  started: send("main-window:started"),
  openChat: send("main-window:open-chat", 1),
  onAnnounce: event("main-window:announce"),
});

export const viewsEdge = edge("views", {
  // Told when the user came out of a view by Escape twice (main/view-keys.ts).
  onOut: event("views:out"),
});
