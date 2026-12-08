// The Screen's drawing stood in for in every renderer test, since jsdom can't draw a remote screen.
import type {
  Clipped,
  NavAction,
  ScreenView,
  ShownPage,
  ViewStatus,
} from "../../src/renderer/app/screen/screen-view";

export interface Drawn {
  picture: "desktop" | "page";
  url: string;
  protocols: string[];
  /** The stream drops, as when the cloud computer goes away. */
  closed: () => void;
  status: (status: ViewStatus) => void;
  clipped: Clipped;
  page: (page: ShownPage) => void;
  goRefused: (url: string) => void;
  navs: { action: NavAction; url: string }[];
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
      page: () => undefined,
      goRefused: () => undefined,
      navs: [],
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
      onPage: (listener) => {
        view.page = listener;
      },
      onGoRefused: (listener) => {
        view.goRefused = listener;
      },
      nav: (action, url = "") => {
        if (!view.viewOnly) view.navs.push({ action, url });
      },
    };
  };
}

export const openScreenView = drawing("desktop");

export const openPageView = drawing("page");
