// The Screen's drawing stood in for in every renderer test, since jsdom can't draw a remote screen.
import type { Clipped, ScreenView, ViewStatus } from "../../src/renderer/app/screen/screen-view";

export interface Drawn {
  /** Which view drew it: noVNC's for a cloud computer's desktop, or the page view's. */
  picture: "desktop" | "page";
  url: string;
  protocols: string[];
  /** The stream drops, as when the cloud computer goes away. */
  closed: () => void;
  /** Atlas's Chrome's word on itself, as the page view passes it on. */
  status: (status: ViewStatus) => void;
  /** Text cut short on its way: `typed` of `whole` characters pasted in or copied out. */
  clipped: Clipped;
  disconnected: boolean;
  viewOnly: boolean;
}

/** Every view drawn since the test began, oldest first. */
export const drawn: Drawn[] = [];

function drawing(picture: Drawn["picture"]) {
  return (_target: HTMLElement, url: string, protocols: string[]): ScreenView => {
    const view: Drawn = {
      picture,
      url,
      protocols,
      closed: () => undefined,
      status: () => undefined,
      clipped: () => undefined,
      disconnected: false,
      viewOnly: true,
    };
    drawn.push(view);
    return {
      canvas: null,
      setViewOnly: (viewOnly) => {
        view.viewOnly = viewOnly;
      },
      disconnect: () => {
        view.disconnected = true;
      },
      onClosed: (listener) => {
        view.closed = listener;
      },
      onStatus: (listener) => {
        view.status = listener;
      },
      onClipped: (listener) => {
        view.clipped = listener;
      },
    };
  };
}

export const openScreenView = drawing("desktop");

/** Stands in for page-view.ts (dom-setup.ts mocks it with this). */
export const openPageView = drawing("page");
