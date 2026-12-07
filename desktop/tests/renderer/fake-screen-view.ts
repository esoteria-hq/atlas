// The Screen's drawing stood in for in every renderer test, since jsdom can't draw a remote screen.
import type { Clipped, ScreenView, ViewStatus } from "../../src/renderer/app/screen/screen-view";

export interface Drawn {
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

export function openScreenView(_target: HTMLElement, url: string, protocols: string[]): ScreenView {
  const view: Drawn = {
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
}
