// The capsule lab (FIX-SPEC-PILL P0): the real capsule, in a frame placed as main places its
// window, over a drawn backdrop, driven by window.__lab. Two documents from one page: the top one
// (`capsule-lab.html`) draws the backdrop and holds the frame; the frame (`#capsule`) is the
// capsule window, with the lab's stand-ins for main and the microphone. Built by
// `vite build --config tests/lab/vite.lab.config.ts`, opened from a file; no server.
import type { CapsuleAction, CapsuleView, CueKind, MicEvent } from "../../src/preload/bridge";
import { capsuleBounds } from "../../src/shared/capsule-place";
import { installLab, type LabWindow, mountCapsule } from "./lab-stand-ins";

/** Messages between the top document and the capsule's frame. */
type ToFrame =
  | { lab: "show"; view: CapsuleView }
  | { lab: "mic"; command: "open" | "close" | "drop" }
  | { lab: "level"; level: number }
  | { lab: "cue"; kind: CueKind }
  | { lab: "keys"; mode: "hold" | "tap" };
type FromFrame = { lab: "sent"; message: CapsuleAction | MicEvent } | { lab: "ready" };

export const BACKDROPS = ["white", "black", "chalk", "text", "photo", "editor"] as const;
export type Backdrop = (typeof BACKDROPS)[number];

declare global {
  interface Window {
    __lab?: unknown;
  }
}

/** The capsule window: the stand-ins, then the capsule. */
function frame(): void {
  const { lab, onSent } = installLab(window);
  // The frame is the capsule window alone: no backdrop, no frame of its own.
  document.getElementById("backdrop")?.remove();
  document.getElementById("capsule")?.remove();
  const root = document.getElementById("root");
  if (!root) throw new Error("the lab page is missing #root");
  const post = (message: FromFrame) => window.parent.postMessage(message, "*");
  onSent((message) => post({ lab: "sent", message }));
  window.addEventListener("message", ({ data }: MessageEvent<ToFrame>) => {
    if (data.lab === "show") lab.show(data.view);
    else if (data.lab === "mic") lab.mic(data.command);
    else if (data.lab === "level") lab.level(data.level);
    else if (data.lab === "cue") lab.cue(data.kind);
    else if (data.lab === "keys")
      void lab.keys.bridge.choose({ ...lab.keys.choices, composeMode: data.mode });
  });
  window.__lab = lab satisfies LabWindow;
  mountCapsule(window, root);
  post({ lab: "ready" });
}

/** A seeded random, so every capture of a backdrop draws the same pixels. */
function seeded(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 1_664_525 + 1_013_904_223) % 4_294_967_296;
    return state / 4_294_967_296;
  };
}

const LOREM =
  "Lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut " +
  "labore et dolore magna aliqua ut enim ad minim veniam quis nostrud exercitation ullamco ";

/** Draws `name` over the whole top document: nothing on it is a real person's screen. */
function drawBackdrop(name: Backdrop, width: number, height: number): void {
  const ground = document.getElementById("backdrop") as HTMLDivElement;
  ground.replaceChildren();
  ground.style.background = "";
  ground.style.color = "";
  if (name === "white" || name === "black" || name === "chalk") {
    ground.style.background = { white: "#ffffff", black: "#000000", chalk: "#f3f2f4" }[name];
    return;
  }
  if (name === "text") {
    ground.style.background = "#ffffff";
    ground.style.color = "#1a1a1a";
    const page = document.createElement("div");
    page.className = "lab-text";
    const random = seeded(7);
    const lines = Math.ceil(height / 18);
    for (let i = 0; i < lines; i++) {
      const line = document.createElement("div");
      const start = Math.floor(random() * 60);
      line.textContent = (LOREM + LOREM + LOREM).slice(start, start + Math.floor(width / 6.4));
      page.append(line);
    }
    ground.append(page);
    return;
  }
  const canvas = document.createElement("canvas");
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  canvas.style.width = `${width}px`;
  canvas.style.height = `${height}px`;
  ground.append(canvas);
  const pen = canvas.getContext("2d");
  if (!pen) return;
  pen.scale(scale, scale);
  const random = seeded(name === "photo" ? 11 : 13);
  if (name === "photo") {
    // Low-frequency colour (big soft blobs), then high-frequency grain.
    pen.fillStyle = "#7b8a6a";
    pen.fillRect(0, 0, width, height);
    for (let i = 0; i < 40; i++) {
      const x = random() * width;
      const y = random() * height;
      const r = 120 + random() * 420;
      const hue = Math.floor(random() * 360);
      const light = 20 + Math.floor(random() * 65);
      const blob = pen.createRadialGradient(x, y, 0, x, y, r);
      blob.addColorStop(0, `hsla(${hue}, 45%, ${light}%, 0.85)`);
      blob.addColorStop(1, `hsla(${hue}, 45%, ${light}%, 0)`);
      pen.fillStyle = blob;
      pen.fillRect(0, 0, width, height);
    }
    const grain = pen.getImageData(0, 0, canvas.width, canvas.height);
    for (let i = 0; i < grain.data.length; i += 4) {
      const noise = (random() - 0.5) * 46;
      grain.data[i] = (grain.data[i] ?? 0) + noise;
      grain.data[i + 1] = (grain.data[i + 1] ?? 0) + noise;
      grain.data[i + 2] = (grain.data[i + 2] ?? 0) + noise;
    }
    pen.putImageData(grain, 0, 0);
    return;
  }
  // The editor: dark ground, coloured code-like lines.
  pen.fillStyle = "#1e1e24";
  pen.fillRect(0, 0, width, height);
  const inks = ["#c678dd", "#98c379", "#61afef", "#e5c07b", "#abb2bf", "#e06c75", "#56b6c2"];
  for (let y = 14; y < height; y += 19) {
    let x = 40 + Math.floor(random() * 6) * 16;
    const pieces = 2 + Math.floor(random() * 7);
    for (let p = 0; p < pieces && x < width - 40; p++) {
      const length = 20 + random() * 140;
      pen.fillStyle = inks[Math.floor(random() * inks.length)] ?? "#abb2bf";
      pen.globalAlpha = 0.85;
      pen.fillRect(x, y, length, 7);
      x += length + 8;
    }
  }
  pen.globalAlpha = 1;
}

/** The top document: the backdrop, the capsule's frame placed as main places its window, and
 * window.__lab, which drives both. */
function top(): void {
  const capsule = document.getElementById("capsule") as HTMLIFrameElement;
  const sent: (CapsuleAction | MicEvent)[] = [];
  let reported = 0;
  let backdrop: Backdrop = "white";
  let size = { width: window.innerWidth, height: window.innerHeight };
  let widest: 420 | 480 | undefined;
  const toFrame = (message: ToFrame) => capsule.contentWindow?.postMessage(message, "*");

  /** As main/capsule.ts's place(): the frame is the work area, the window at its foot. */
  const place = () => {
    const area = { x: 0, y: 0, ...size };
    const bounds = capsuleBounds({ area, height: Math.max(reported, 0) });
    capsule.style.left = `${bounds.x}px`;
    capsule.style.top = `${bounds.y}px`;
    capsule.style.width = `${bounds.width}px`;
    capsule.style.height = `${bounds.height}px`;
  };

  let ready: () => void = () => undefined;
  const frameReady = new Promise<void>((resolve) => (ready = resolve));
  window.addEventListener("message", ({ data }: MessageEvent<FromFrame>) => {
    if (data.lab === "ready") ready();
    if (data.lab !== "sent") return;
    sent.push(data.message);
    if ("kind" in data.message && data.message.kind === "height") {
      reported = data.message.height;
      place();
    }
  });
  window.addEventListener("resize", () => {
    size = { width: window.innerWidth, height: window.innerHeight };
    drawBackdrop(backdrop, size.width, size.height);
    place();
  });

  window.__lab = {
    ready: () => frameReady,
    show: (view: CapsuleView) => {
      const shown =
        view.kind !== "hidden" &&
        (view.kind === "listening" || view.kind === "answer") &&
        widest !== undefined
          ? { ...view, sheetWidest: widest }
          : view;
      toFrame({ lab: "show", view: shown as CapsuleView });
    },
    mic: (command: "open" | "close" | "drop") => toFrame({ lab: "mic", command }),
    level: (level: number) => toFrame({ lab: "level", level }),
    cue: (kind: CueKind) => toFrame({ lab: "cue", kind }),
    keys: (mode: "hold" | "tap") => toFrame({ lab: "keys", mode }),
    actions: () =>
      sent.filter(
        (each) =>
          "kind" in each &&
          !("takeId" in each) &&
          each.kind !== "height" &&
          each.kind !== "ready" &&
          each.kind !== "glass",
      ),
    backdrop: (name: Backdrop) => {
      backdrop = name;
      drawBackdrop(name, size.width, size.height);
    },
    /** The frame (the display's work area) the capsule is placed in; the page is sized to it by
     * the capture script, which sets the viewport. */
    frame: (width: number, height: number) => {
      size = { width, height };
      drawBackdrop(backdrop, width, height);
      place();
    },
    /** What main tells the renderer of the display's width (P7, P15): the sheet's widest. */
    widest: (px: 420 | 480 | undefined) => {
      widest = px;
    },
    bounds: () => capsule.getBoundingClientRect().toJSON() as DOMRect,
  };
  drawBackdrop(backdrop, size.width, size.height);
  place();
  capsule.src = `${location.href.split("#")[0]}#capsule`;
}

if (window.location.hash === "#capsule") frame();
else top();
