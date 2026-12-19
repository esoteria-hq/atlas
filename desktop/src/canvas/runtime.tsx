// What a Canvas's sealed frame runs: React and the kit in one inline script, and
// `AtlasCanvas.mount`.
import { Component, type ReactNode } from "react";
import * as jsxRuntime from "react/jsx-runtime";
import { createRoot } from "react-dom/client";
import { guardKeys } from "../renderer/components/fresh-press-guard";
import * as kit from "./kit";
import {
  connectHost,
  type HostMessage,
  PICKED_MOST,
  type Picked,
  setSharedCanvas,
} from "./kit/host";
import { type FedSource, feedPictures, feedSources } from "./kit/live-store";
import type { SourceJson } from "./kit/sources";
import { stylesheet } from "./kit/styles";
import { DARK, LIGHT, ThemeContext } from "./kit/theme";
import type { CanvasTheme } from "../shared/canvas-theme";
import { isRecord } from "../shared/narrow";

export type CanvasModule = (
  require: (name: string) => unknown,
  exports: { default?: unknown },
) => void;

export interface MountOptions {
  theme: CanvasTheme;
  sources?: unknown;
  pictures?: unknown;
  /** The nonce the page's policy runs its scripts and styles by, where it names one. */
  nonce?: string;
  shared?: boolean;
  initialScrollY?: number;
}

function picturesIn(given: unknown): Record<string, string> {
  if (!isRecord(given)) return {};
  return Object.fromEntries(
    Object.entries(given).filter(
      (entry): entry is [string, string] =>
        typeof entry[1] === "string" && /^data:image\/(png|jpeg|gif|webp);base64,/.test(entry[1]),
    ),
  );
}

function sourcesIn(given: unknown): Record<string, FedSource> {
  if (!isRecord(given)) return {};
  const kept: Record<string, FedSource> = {};
  for (const [id, source] of Object.entries(given)) {
    if (!isRecord(source) || !("value" in source)) continue;
    const { asOf } = source;
    if (asOf !== null && typeof asOf !== "number") continue;
    kept[id] = { value: jsonOf(source["value"]), asOf };
  }
  return kept;
}

function jsonOf(value: unknown): SourceJson {
  if (value === null || typeof value === "string" || typeof value === "boolean") return value;
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (Array.isArray(value)) return value.map(jsonOf);
  if (isRecord(value))
    return Object.fromEntries(Object.entries(value).map(([key, each]) => [key, jsonOf(each)]));
  return null;
}

const MODULES: Record<string, unknown> = {
  "atlas/canvas": kit,
  "react/jsx-runtime": jsxRuntime,
};

function required(name: string): unknown {
  if (!(name in MODULES)) throw new Error(`A Canvas imports only "atlas/canvas", not "${name}".`);
  return MODULES[name];
}

class Drawn extends Component<{ children: ReactNode }, { failed?: string }> {
  override state: { failed?: string } = {};

  static getDerivedStateFromError(error: unknown): { failed: string } {
    return { failed: error instanceof Error ? error.message : String(error) };
  }

  override render(): ReactNode {
    if (this.state.failed === undefined) return this.props.children;
    return (
      <main className="ac-page" data-width="column">
        <p className="ac-text">This Canvas couldn&apos;t be drawn: {this.state.failed}</p>
      </main>
    );
  }
}

function picking(on: boolean): void {
  document.body.dataset["canvasPicking"] = String(on);
}

export function pickedAt(target: EventTarget | null): Picked | null {
  if (!(target instanceof Element)) return null;
  const block = target.closest<HTMLElement>("[data-canvas-at]");
  const at = block?.dataset["canvasAt"];
  if (!block || !at) return null;
  const row = target.closest<HTMLElement>("[data-canvas-row]");
  const inside = row !== null && block.contains(row) ? row : null;
  const index = Number(inside?.dataset["canvasRow"]);
  const words = wordsOf(inside ?? block);
  return {
    at,
    block: block.dataset["canvasBlock"] ?? "",
    row: inside && Number.isInteger(index) ? index : null,
    text: words.slice(0, PICKED_MOST),
  };
}

function wordsOf(element: Element): string {
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  const pieces: string[] = [];
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const piece = (node.textContent ?? "").replace(/\s+/g, " ").trim();
    if (piece) pieces.push(piece);
  }
  return pieces.join(" ");
}

const ALLOWED_LINK_SCHEMES = new Set(["http:", "https:", "mailto:"]);

function externalLinkOf(href: string): string | null {
  try {
    const parsed = new URL(href);
    return ALLOWED_LINK_SCHEMES.has(parsed.protocol) ? parsed.href : null;
  } catch {
    return null;
  }
}

const SCROLL_THROTTLE_MS = 80;
let listening = false;
let scrollTimer: ReturnType<typeof setTimeout> | undefined;
let lastScrollSentAt = 0;

function reportScroll(): void {
  lastScrollSentAt = Date.now();
  tell({ kind: "scroll", y: window.scrollY });
}

function listen(): void {
  if (listening) return;
  listening = true;
  window.addEventListener("message", (event: MessageEvent<unknown>) => {
    if (event.source !== window.parent) return;
    const asked: unknown = isRecord(event.data) ? event.data["atlasCanvas"] : undefined;
    if (isRecord(asked) && asked["kind"] === "pick") picking(asked["on"] === true);
    if (isRecord(asked) && asked["kind"] === "sources") feedSources(sourcesIn(asked["sources"]));
    if (isRecord(asked) && asked["kind"] === "pictures")
      feedPictures(picturesIn(asked["pictures"]));
    if (
      isRecord(asked) &&
      asked["kind"] === "scroll_to" &&
      typeof asked["y"] === "number" &&
      Number.isFinite(asked["y"])
    ) {
      window.scrollTo(0, Math.max(0, asked["y"]));
    }
  });
  window.addEventListener(
    "scroll",
    () => {
      const remaining = SCROLL_THROTTLE_MS - (Date.now() - lastScrollSentAt);
      if (remaining <= 0) {
        if (scrollTimer !== undefined) {
          clearTimeout(scrollTimer);
          scrollTimer = undefined;
        }
        reportScroll();
      } else if (scrollTimer === undefined) {
        scrollTimer = setTimeout(() => {
          scrollTimer = undefined;
          reportScroll();
        }, remaining);
      }
    },
    { passive: true },
  );
  // Capturing, so a picked control doesn't act and external links always go through the host guard.
  document.addEventListener(
    "click",
    (event) => {
      if (document.body.dataset["canvasPicking"] === "true") {
        const picked = pickedAt(event.target);
        if (picked === null) return;
        event.preventDefault();
        event.stopPropagation();
        picking(false);
        tell({ kind: "selection", ...picked });
        return;
      }
      if (!(event.target instanceof Element)) return;
      const anchor = event.target.closest<HTMLAnchorElement>("a[href]");
      if (anchor === null) return;
      const raw = anchor.getAttribute("href")?.trim() ?? "";
      if (!raw || raw.startsWith("#")) return;
      event.preventDefault();
      event.stopPropagation();
      const url = externalLinkOf(raw);
      if (url !== null) tell({ kind: "open_link", url });
    },
    true,
  );
}

function tell(message: HostMessage): void {
  window.parent.postMessage({ atlasCanvas: message }, "*");
}

const isComponent = (value: unknown): value is () => ReactNode => typeof value === "function";

export function mount(module: CanvasModule, options: MountOptions): void {
  guardKeys(window);
  const theme = options.theme === "dark" ? DARK : LIGHT;
  const style = document.createElement("style");
  if (options.nonce) style.nonce = options.nonce;
  style.textContent = stylesheet(theme);
  document.head.append(style);
  connectHost(tell);
  setSharedCanvas(options.shared === true);
  feedSources(sourcesIn(options.sources));
  feedPictures(picturesIn(options.pictures));
  listen();
  const exports: { default?: unknown } = {};
  module(required, exports);
  const Canvas = exports.default;
  const root = document.getElementById("canvas");
  if (!isComponent(Canvas) || root === null) {
    throw new Error("A Canvas default-exports the component that draws it.");
  }
  createRoot(root).render(
    <ThemeContext.Provider value={theme}>
      <Drawn>
        <Canvas />
      </Drawn>
    </ThemeContext.Provider>,
  );
  const initialY = options.initialScrollY;
  if (typeof initialY === "number" && Number.isFinite(initialY)) {
    window.requestAnimationFrame(() => {
      window.scrollTo(0, Math.max(0, initialY));
    });
  }
}

declare global {
  interface Window {
    AtlasCanvas?: { mount: typeof mount };
  }
}

window.AtlasCanvas = { mount };
