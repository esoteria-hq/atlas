// The Screen's picture of Atlas's Chrome: the page frames the engine's /screen socket carries,
// painted onto a canvas, and what the user does sent back while they hold it. The twin of
// screen-view.ts (a cloud computer's desktop); screen-stream picks one by place.
//
// The paint-latest loop is adapted from playwriter's `useCdpScreencast`
// (website/src/components/cdp-screencast.tsx, https://github.com/remorses/playwriter, MIT License,
// Copyright (c) 2026 Tommy D. Rossi), whose licence is in THIRD_PARTY_NOTICES.md.
import { CLIPBOARD_TEXT_LIMIT } from "../../../shared/clipboard";
import { oneTimer } from "../../lib/timers";
import { decode, encode, type FromViewer, MAX_TEXT, type ToViewer } from "./page-frames";
import { keyOf, mouseNavAction, onPicture, pointerOf, wheelOf } from "./page-input";
import type {
  Clipped,
  DownloadItem,
  ScreenView,
  ScreenViewOptions,
  ShownDialog,
  ShownFileChooser,
  ShownMedia,
  ShownPage,
  TabItem,
  ViewStatus,
} from "./screen-view";

const MAX_SIDE = 16_384;
const MOVE_THROTTLE_MS = 50;
const VIEW_DEBOUNCE_MS = 120;
const EXPAND_JUMP_PX = 200;

export function openScreenView(
  target: HTMLElement,
  url: string,
  protocols: string[],
  options?: ScreenViewOptions,
): ScreenView {
  const platform = window.atlas.platform;
  const canvas = document.createElement("canvas");
  canvas.tabIndex = 0;
  canvas.style.cssText = "display:block;width:100%;height:100%;object-fit:contain;outline:none";
  const field = document.createElement("textarea");
  field.tabIndex = -1;
  field.setAttribute("aria-label", "Atlas's browser's page");
  field.autocomplete = "off";
  field.spellcheck = false;
  field.style.cssText =
    "position:absolute;left:0;top:0;width:1px;height:1px;opacity:0;padding:0;border:0;resize:none;overflow:hidden;pointer-events:none";
  target.append(canvas, field);

  const socket = new WebSocket(url, protocols);
  socket.binaryType = "arraybuffer";
  const closed: (() => void)[] = [];
  const statuses: ((status: ViewStatus) => void)[] = [];
  const clipped: Clipped[] = [];
  const shownPages: ((page: ShownPage) => void)[] = [];
  const goRefused: ((url: string) => void)[] = [];
  const tabsListeners: ((tabs: TabItem[]) => void)[] = [];
  const dialogListeners: ((dialog: ShownDialog) => void)[] = [];
  const chooserListeners: ((chooser: ShownFileChooser) => void)[] = [];
  const downloadsListeners: ((downloads: DownloadItem[]) => void)[] = [];
  const mediaListeners: ((media: ShownMedia) => void)[] = [];
  let viewOnly = true;
  let leaving = false;
  const listening = new AbortController();
  const { signal } = listening;
  let shown: number | null = null;
  const pressedButtons = new Set<number>();
  let lastView = "";
  let lastWidth = 0;
  let lastHeight = 0;
  const resizeTimer = oneTimer();

  const send = (message: FromViewer) => {
    if (socket.readyState !== WebSocket.OPEN) return;
    try {
      socket.send(encode(message));
    } catch {
      // Ignore unencodable transient input (e.g. non-finite coordinates).
    }
  };

  const readView = (): FromViewer | null => {
    const box = target.getBoundingClientRect();
    if (box.width <= 0 || box.height <= 0) return null;
    const side = (length: number) => Math.min(MAX_SIDE, Math.max(1, Math.round(length)));
    const dpr = Math.min(16, Math.max(0.5, window.devicePixelRatio || 1));
    const scale = options?.maxScale !== undefined ? Math.min(dpr, options.maxScale) : dpr;
    return {
      type: "view",
      width: side(box.width),
      height: side(box.height),
      scale,
      keys: platform === "darwin" ? "mac" : "pc",
    };
  };

  const sendView = () => {
    resizeTimer.cancel();
    if (socket.readyState !== WebSocket.OPEN) return;
    const view = readView();
    if (!view || view.type !== "view") return;
    const said = JSON.stringify(view);
    if (said === lastView) return;
    lastView = said;
    lastWidth = view.width;
    lastHeight = view.height;
    send(view);
  };
  const scheduleView = () => {
    if (socket.readyState !== WebSocket.OPEN) return;
    const view = readView();
    if (!view || view.type !== "view") return;
    const jumped =
      lastWidth === 0 ||
      Math.abs(view.width - lastWidth) >= EXPAND_JUMP_PX ||
      Math.abs(view.height - lastHeight) >= EXPAND_JUMP_PX;
    if (jumped) {
      sendView();
      return;
    }
    resizeTimer.start(VIEW_DEBOUNCE_MS, sendView);
  };

  const sizes = new ResizeObserver(scheduleView);
  sizes.observe(target);
  window.addEventListener("resize", scheduleView, { signal });

  let lastMoveAt = -Infinity;
  let pendingMove: FromViewer | null = null;
  const moveTimer = oneTimer();
  const clearPendingMove = () => {
    pendingMove = null;
    moveTimer.cancel();
  };
  const sendMove = (message: FromViewer) => {
    const now = Date.now();
    const wait = MOVE_THROTTLE_MS - (now - lastMoveAt);
    if (wait <= 0) {
      clearPendingMove();
      lastMoveAt = now;
      send(message);
      return;
    }
    pendingMove = message;
    if (!moveTimer.armed()) {
      moveTimer.start(wait, () => {
        const queued = pendingMove;
        pendingMove = null;
        if (queued && !viewOnly && !leaving) {
          lastMoveAt = Date.now();
          send(queued);
        }
      });
    }
  };

  let newest: { seq: number; bytes: Uint8Array; mime: "image/jpeg" | "image/png" } | null = null;
  let painting = false;
  const paintNewest = () => {
    const next = newest;
    newest = null;
    if (!next || leaving) {
      painting = false;
      return;
    }
    painting = true;
    createImageBitmap(new Blob([next.bytes.slice()], { type: next.mime })).then(
      (bitmap) => {
        if (!leaving) {
          if (canvas.width !== bitmap.width) canvas.width = bitmap.width;
          if (canvas.height !== bitmap.height) canvas.height = bitmap.height;
          canvas.getContext("2d")?.drawImage(bitmap, 0, 0);
          shown = next.seq;
        }
        bitmap.close();
        paintNewest();
      },
      () => paintNewest(),
    );
  };

  const copiedOut = (text: string) => {
    if (!text) return;
    const kept = text.slice(0, CLIPBOARD_TEXT_LIMIT);
    const clipboard = window.atlas.clipboard;
    void (clipboard ? clipboard.writeText(kept) : navigator.clipboard?.writeText(kept));
    if (kept.length < text.length)
      clipped.forEach((listener) => listener("copied", kept.length, text.length));
  };

  const heard = (message: ToViewer) => {
    if (message.type === "frame") {
      newest = { seq: message.seq, bytes: message.jpeg, mime: "image/jpeg" };
      if (!painting) paintNewest();
    } else if (message.type === "crisp_frame") {
      newest = { seq: message.seq, bytes: message.png, mime: "image/png" };
      if (!painting) paintNewest();
    } else if (message.type === "cursor") {
      if (!viewOnly) canvas.style.cursor = message.cursor;
    } else if (message.type === "status") {
      statuses.forEach((listener) => listener({ chrome: message.chrome, window: message.window }));
    } else if (message.type === "page") {
      shownPages.forEach((listener) =>
        listener({
          url: message.url,
          title: message.title,
          back: message.back,
          forward: message.forward,
        }),
      );
    } else if (message.type === "go_refused") {
      goRefused.forEach((listener) => listener(message.url));
    } else if (message.type === "tabs") {
      tabsListeners.forEach((listener) => listener(message.tabs));
    } else if (message.type === "dialog") {
      dialogListeners.forEach((listener) =>
        listener({
          kind: message.kind,
          message: message.message,
          defaultText: message.defaultText,
          open: message.open,
        }),
      );
    } else if (message.type === "file_chooser") {
      chooserListeners.forEach((listener) =>
        listener({ multiple: message.multiple, open: message.open }),
      );
    } else if (message.type === "downloads") {
      downloadsListeners.forEach((listener) => listener(message.downloads));
    } else if (message.type === "download_data") {
      saveBytes(message.name, message.data);
    } else if (message.type === "media") {
      mediaListeners.forEach((listener) =>
        listener({
          hasMedia: message.hasMedia,
          playing: message.playing,
          muted: message.muted,
        }),
      );
    } else copiedOut(message.text);
  };

  socket.addEventListener("open", sendView);
  socket.addEventListener("message", (event: MessageEvent<unknown>) => {
    if (!(event.data instanceof ArrayBuffer)) return;
    let message: ToViewer | null;
    try {
      message = decode(event.data);
    } catch {
      socket.close();
      return;
    }
    if (message) heard(message);
  });
  const leave = () => {
    leaving = true;
    resizeTimer.cancel();
    clearPendingMove();
    delete target.dataset.keysPass;
    listening.abort();
    sizes.disconnect();
    socket.close();
    canvas.remove();
    field.remove();
  };
  socket.addEventListener("close", () => {
    if (leaving) return;
    leave();
    closed.forEach((listener) => listener());
  });

  const aim = (event: MouseEvent, clamp = false) => {
    if (shown === null) return null;
    const point = onPicture(
      canvas.getBoundingClientRect(),
      canvas,
      event.clientX,
      event.clientY,
      clamp,
    );
    return point && { seq: shown, ...point };
  };
  const holding = (event: Event) => {
    if (viewOnly) return false;
    event.preventDefault();
    return true;
  };

  const text = (value: string, way: "pasted" | null = null) => {
    const kept = value.slice(0, MAX_TEXT);
    if (kept) send({ type: "text", text: kept });
    if (way && kept.length < value.length)
      clipped.forEach((listener) => listener(way, kept.length, value.length));
  };
  canvas.addEventListener(
    "mousedown",
    (event) => {
      if (!holding(event)) return;
      field.focus({ preventScroll: true });
      const mouseNav = mouseNavAction(event.button);
      if (mouseNav) {
        send({ type: "nav", action: mouseNav, url: "" });
        return;
      }
      const point = aim(event);
      if (!point) return;
      clearPendingMove();
      pressedButtons.add(event.button);
      send({ ...pointerOf(event, "down"), ...point });
    },
    { signal },
  );
  window.addEventListener(
    "mouseup",
    (event) => {
      if (!pressedButtons.delete(event.button) || viewOnly) return;
      clearPendingMove();
      const point = aim(event, true);
      if (point) send({ ...pointerOf(event, "up"), ...point });
    },
    { signal },
  );
  window.addEventListener(
    "mousemove",
    (event) => {
      if (viewOnly) return;
      const dragging = pressedButtons.size > 0;
      if (!dragging && event.target !== canvas) return;
      const point = aim(event, dragging);
      if (point) sendMove({ ...pointerOf(event, "move"), ...point });
    },
    { signal },
  );
  canvas.addEventListener(
    "wheel",
    (event) => {
      if (!holding(event)) return;
      clearPendingMove();
      const point = aim(event);
      const box = canvas.getBoundingClientRect();
      if (point) send({ ...wheelOf(event, box.height, box.width), ...point });
    },
    { signal, passive: false },
  );
  canvas.addEventListener("contextmenu", (event) => void holding(event), { signal });
  canvas.addEventListener(
    "focus",
    () => {
      if (!viewOnly) field.focus({ preventScroll: true });
    },
    { signal },
  );
  for (const type of ["keydown", "keyup"] as const)
    field.addEventListener(
      type,
      (event) => {
        if (viewOnly) return;
        const key = keyOf(event, type === "keydown" ? "down" : "up", platform);
        if (!key) return;
        event.preventDefault();
        event.stopPropagation();
        send(key);
      },
      { signal },
    );
  field.addEventListener(
    "compositionend",
    (event) => {
      field.value = "";
      if (!viewOnly) text(event.data);
    },
    { signal },
  );
  field.addEventListener(
    "input",
    (event) => {
      if (event.isComposing) return;
      const typed = field.value;
      field.value = "";
      if (!viewOnly) text(typed);
    },
    { signal },
  );
  for (const type of ["copy", "cut"] as const)
    field.addEventListener(
      type,
      (event) => {
        if (holding(event)) send({ type: "copy", cut: type === "cut" });
      },
      { signal },
    );
  field.addEventListener(
    "paste",
    (event) => {
      if (holding(event)) text(event.clipboardData?.getData("text/plain") ?? "", "pasted");
    },
    { signal },
  );

  return {
    canvas,
    setViewOnly: (only) => {
      viewOnly = only;
      if (only) {
        clearPendingMove();
        pressedButtons.clear();
        canvas.style.cursor = "";
        field.blur();
        delete target.dataset.keysPass;
      } else {
        target.dataset.keysPass = "";
        const active = document.activeElement;
        if (!active || (active.tagName !== "INPUT" && active.tagName !== "TEXTAREA")) {
          field.focus({ preventScroll: true });
        }
      }
    },
    disconnect: leave,
    onClosed: (listener) => closed.push(listener),
    onStatus: (listener) => statuses.push(listener),
    onClipped: (listener) => clipped.push(listener),
    onPage: (listener) => shownPages.push(listener),
    onGoRefused: (listener) => goRefused.push(listener),
    nav: (action, url = "") => {
      if (!viewOnly) send({ type: "nav", action, url });
    },
    onTabs: (listener) => tabsListeners.push(listener),
    onDialog: (listener) => dialogListeners.push(listener),
    tabAction: (action, tabId = "", url = "") => {
      if (!viewOnly) send({ type: "tab", action, tabId, url });
    },
    answerDialog: (accept, text = "") => {
      if (!viewOnly) send({ type: "dialog_answer", accept, text });
    },
    find: (query, forward = true) => {
      if (!viewOnly) send({ type: "find", query, forward });
    },
    zoom: (level) => {
      if (!viewOnly) send({ type: "zoom", level });
    },
    onFileChooser: (listener) => chooserListeners.push(listener),
    onDownloads: (listener) => downloadsListeners.push(listener),
    onMedia: (listener) => mediaListeners.push(listener),
    uploadFile: (name, data) => {
      if (!viewOnly) send({ type: "file_upload", name, data });
    },
    saveDownload: (id) => {
      send({ type: "download_get", id });
    },
    mediaAction: (action) => {
      if (!viewOnly) send({ type: "media_action", action });
    },
  };
}

function saveBytes(name: string, data: Uint8Array) {
  if (typeof URL.createObjectURL !== "function") return;
  const href = URL.createObjectURL(new Blob([data.slice()]));
  const link = document.createElement("a");
  link.href = href;
  link.download = name || "download";
  link.style.display = "none";
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(href);
}
