// What a Canvas's sealed frame runs: React and the kit, built into one script
// (`canvas/vite.config.ts`) that the frame's page carries inline, and `AtlasCanvas.mount`, which
// runs the compiled Canvas module and draws it in the app's theme. The module reaches only the kit
// and React's JSX runtime through the `require` given to it; what it says to the window goes
// through `postMessage` to the frame's parent, which listens to this frame alone. The parent may
// ask it to pick: the next click on a block names the block's place in the source, and the row
// and words clicked, instead of acting (.scratch/files-and-documents/issues/18).
import { Component, type ReactNode } from "react";
import * as jsxRuntime from "react/jsx-runtime";
import { createRoot } from "react-dom/client";
import { guardKeys } from "../renderer/components/fresh-press-guard";
import * as kit from "./kit";
import { connectHost, type HostMessage, PICKED_MOST, type Picked } from "./kit/host";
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
  /** The values the Canvas's live sources held as the page was served (a share's, the website's),
   * by source id; the side pane sends newer ones in messages. */
  sources?: unknown;
  /** The pictures it keeps, as `data:` addresses by name; the side pane sends them in a message. */
  pictures?: unknown;
}

/** Pictures as a page or a message carries them: only `data:` addresses of an image are kept. */
function picturesIn(given: unknown): Record<string, string> {
  if (!isRecord(given)) return {};
  return Object.fromEntries(
    Object.entries(given).filter(
      (entry): entry is [string, string] =>
        typeof entry[1] === "string" && /^data:image\/(png|jpeg|gif|webp);base64,/.test(entry[1]),
    ),
  );
}

/** Sources as a page or a message carries them, the ones of the right shape kept. */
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

/** `value` as JSON: anything JSON can't hold is null. */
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

/** The block a click landed on, as the parent hears of it; null off any block. */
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

/** An element's words as read: each piece of text in it, a space between (a row's cells). */
function wordsOf(element: Element): string {
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  const pieces: string[] = [];
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const piece = (node.textContent ?? "").replace(/\s+/g, " ").trim();
    if (piece) pieces.push(piece);
  }
  return pieces.join(" ");
}

let listening = false;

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
  });
  // Capturing, so a picked control doesn't act as well.
  document.addEventListener(
    "click",
    (event) => {
      if (document.body.dataset["canvasPicking"] !== "true") return;
      const picked = pickedAt(event.target);
      if (picked === null) return;
      event.preventDefault();
      event.stopPropagation();
      picking(false);
      tell({ kind: "selection", ...picked });
    },
    true,
  );
}

function tell(message: HostMessage): void {
  window.parent.postMessage({ atlasCanvas: message }, "*");
}

const isComponent = (value: unknown): value is () => ReactNode => typeof value === "function";

export function mount(module: CanvasModule, options: MountOptions): void {
  // A key that acts takes only a fresh press on the Canvas's page too.
  guardKeys(window);
  const theme = options.theme === "dark" ? DARK : LIGHT;
  const style = document.createElement("style");
  style.textContent = stylesheet(theme);
  document.head.append(style);
  connectHost(tell);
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
}

declare global {
  interface Window {
    AtlasCanvas?: { mount: typeof mount };
  }
}

window.AtlasCanvas = { mount };
