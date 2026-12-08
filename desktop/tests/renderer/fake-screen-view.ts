// The Screen's drawing stood in for in every renderer test, since jsdom can't draw a remote screen.
import type {
  Clipped,
  DownloadItem,
  MediaOp,
  NavAction,
  ScreenView,
  ShownDialog,
  ShownFileChooser,
  ShownMedia,
  ShownPage,
  TabItem,
  TabOp,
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
  tabs: (tabs: TabItem[]) => void;
  dialog: (dialog: ShownDialog) => void;
  fileChooser: (chooser: ShownFileChooser) => void;
  downloads: (downloads: DownloadItem[]) => void;
  media: (media: ShownMedia) => void;
  navs: { action: NavAction; url: string }[];
  tabActions: { action: TabOp; tabId: string; url: string }[];
  dialogAnswers: { accept: boolean; text: string }[];
  finds: { query: string; forward: boolean }[];
  zooms: number[];
  uploads: { name: string; data: Uint8Array }[];
  savedDownloads: string[];
  mediaActions: MediaOp[];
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
      tabs: () => undefined,
      dialog: () => undefined,
      fileChooser: () => undefined,
      downloads: () => undefined,
      media: () => undefined,
      navs: [],
      tabActions: [],
      dialogAnswers: [],
      finds: [],
      zooms: [],
      uploads: [],
      savedDownloads: [],
      mediaActions: [],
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
      onTabs: (listener) => {
        view.tabs = listener;
      },
      onDialog: (listener) => {
        view.dialog = listener;
      },
      tabAction: (action, tabId = "", url = "") => {
        if (!view.viewOnly) view.tabActions.push({ action, tabId, url });
      },
      answerDialog: (accept, text = "") => {
        if (!view.viewOnly) view.dialogAnswers.push({ accept, text });
      },
      find: (query, forward = true) => {
        if (!view.viewOnly) view.finds.push({ query, forward });
      },
      zoom: (level) => {
        if (!view.viewOnly) view.zooms.push(level);
      },
      onFileChooser: (listener) => {
        view.fileChooser = listener;
      },
      onDownloads: (listener) => {
        view.downloads = listener;
      },
      onMedia: (listener) => {
        view.media = listener;
      },
      uploadFile: (name, data) => {
        if (!view.viewOnly) view.uploads.push({ name, data });
      },
      saveDownload: (id) => {
        view.savedDownloads.push(id);
      },
      mediaAction: (action) => {
        if (!view.viewOnly) view.mediaActions.push(action);
      },
    };
  };
}

export const openScreenView = drawing("desktop");

export const openPageView = drawing("page");
