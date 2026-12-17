// window.atlas.mainWindow and .views. Main answers in main/windows.ts and main/startup-window.ts,
// and tells it from main/windows.ts and main/view-keys.ts.
import type { MainWindowPage } from "../bridge";
import { edge, event, invoke, send } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    mainWindow: {
      /** Consume the last tray page request, including one made before the window loaded. */
      takeNavigation(): Promise<MainWindowPage | null>;
      onNavigate(listener: () => void): () => void;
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
      /** Open a chat in a secondary desktop window, or focus it if already popped out. Absent in
       * the website, which opens a new browser tab instead. */
      openChatWindow?(sessionId: string): void;
      /** Each announcement main makes for a screen reader where the helper can't (Windows), for
       * the window's live region (main/announcer.ts); returns the unsubscribe. Absent in the
       * website. */
      onAnnounce?(listener: (words: string) => void): () => void;
      /** Sampled slow animation frame summary from the main window (`desktop.long_frame` beat).
       * Absent in the website. */
      longFrame?(detail: string): void;
    };
    /** A connected app's view in the main window (main/view-keys.ts); absent in the website. */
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
  openChatWindow: send("main-window:open-chat-window", 1),
  onAnnounce: event("main-window:announce"),
  longFrame: send("main-window:long-frame", 1),
});

export const viewsEdge = edge("views", {
  onOut: event("views:out"),
});
