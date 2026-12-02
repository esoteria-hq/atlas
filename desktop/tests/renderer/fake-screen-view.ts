// The Screen's drawing stood in for in every renderer test (dom-setup.ts mocks screen-view with
// this): jsdom can't draw a remote screen. Each view the Screen opened is kept, with the address
// and token it was asked to draw from, whether it takes the rep's input, and whether it let go.
import type { ScreenView } from "../../src/renderer/app/screen/screen-view";

export interface Drawn {
  url: string;
  protocols: string[];
  /** The stream drops, as when the cloud computer goes away. */
  closed: () => void;
  /** The user's ⌘V typed `typed` of the clipboard's `whole` characters. */
  pasted: (typed: number, whole: number) => void;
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
    pasted: () => undefined,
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
    onPasted: (listener) => {
      view.pasted = listener;
    },
  };
}
