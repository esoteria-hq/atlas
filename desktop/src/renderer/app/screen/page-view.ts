// The Screen's picture of Atlas's Chrome: the page frames the engine's /screen socket carries,
// painted onto a canvas, and what the user does sent back while they hold it. The twin of
// screen-view.ts (a cloud computer's desktop); screen-stream picks one by place.
//
// The paint-latest loop is adapted from playwriter's `useCdpScreencast`
// (website/src/components/cdp-screencast.tsx, https://github.com/remorses/playwriter, MIT License,
// Copyright (c) 2026 Tommy D. Rossi), whose licence is in THIRD_PARTY_NOTICES.md.
import { CLIPBOARD_TEXT_LIMIT } from "../../../shared/clipboard";
import { decode, encode, type FromViewer, MAX_TEXT, type ToViewer } from "./page-frames";
import { keyOf, onPicture, pointerOf, wheelOf } from "./page-input";
import type { Clipped, ScreenView, ShownPage, ViewStatus } from "./screen-view";

const MAX_SIDE = 16_384;

export function openScreenView(target: HTMLElement, url: string, protocols: string[]): ScreenView {
  const platform = window.atlas.platform;
  const canvas = document.createElement("canvas");
  canvas.style.cssText = "display:block;width:100%;height:100%;object-fit:contain";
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
  let viewOnly = true;
  let leaving = false;
  const listening = new AbortController();
  const { signal } = listening;
  let shown: number | null = null;
  let pressed = false;
  let lastView = "";

  const send = (message: FromViewer) => {
    if (socket.readyState === WebSocket.OPEN) socket.send(encode(message));
  };

  const sendView = () => {
    if (socket.readyState !== WebSocket.OPEN) return;
    const box = target.getBoundingClientRect();
    const side = (length: number) => Math.min(MAX_SIDE, Math.max(1, Math.round(length)));
    const view: FromViewer = {
      type: "view",
      width: side(box.width),
      height: side(box.height),
      scale: window.devicePixelRatio || 1,
      keys: platform === "darwin" ? "mac" : "pc",
    };
    const said = JSON.stringify(view);
    if (said === lastView) return;
    lastView = said;
    send(view);
  };
  const sizes = new ResizeObserver(sendView);
  sizes.observe(target);

  let newest: { seq: number; jpeg: Uint8Array } | null = null;
  let painting = false;
  const paintNewest = () => {
    const next = newest;
    newest = null;
    if (!next || leaving) {
      painting = false;
      return;
    }
    painting = true;
    createImageBitmap(new Blob([next.jpeg.slice()], { type: "image/jpeg" })).then(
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
    const kept = text.slice(0, CLIPBOARD_TEXT_LIMIT);
    const clipboard = window.atlas.clipboard;
    void (clipboard ? clipboard.writeText(kept) : navigator.clipboard?.writeText(kept));
    if (kept.length < text.length)
      clipped.forEach((listener) => listener("copied", kept.length, text.length));
  };

  const heard = (message: ToViewer) => {
    if (message.type === "frame") {
      newest = message;
      if (!painting) paintNewest();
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
      const point = aim(event);
      if (!point) return;
      pressed = true;
      send({ ...pointerOf(event, "down"), ...point });
    },
    { signal },
  );
  window.addEventListener(
    "mouseup",
    (event) => {
      if (!pressed || viewOnly) return;
      pressed = false;
      const point = aim(event, true);
      if (point) send({ ...pointerOf(event, "up"), ...point });
    },
    { signal },
  );
  canvas.addEventListener(
    "mousemove",
    (event) => {
      if (viewOnly) return;
      const point = aim(event);
      if (point) send({ ...pointerOf(event, "move"), ...point });
    },
    { signal },
  );
  canvas.addEventListener(
    "wheel",
    (event) => {
      if (!holding(event)) return;
      const point = aim(event);
      if (point) send({ ...wheelOf(event, canvas.getBoundingClientRect().height), ...point });
    },
    { signal, passive: false },
  );
  canvas.addEventListener("contextmenu", (event) => void holding(event), { signal });
  for (const type of ["keydown", "keyup"] as const)
    field.addEventListener(
      type,
      (event) => {
        if (viewOnly) return;
        const key = keyOf(event, type === "keydown" ? "down" : "up", platform);
        if (!key) return;
        event.preventDefault();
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
        pressed = false;
        field.blur();
        delete target.dataset.keysPass;
      } else target.dataset.keysPass = "";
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
  };
}
