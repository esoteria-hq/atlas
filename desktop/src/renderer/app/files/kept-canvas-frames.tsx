// Canvas frames kept drawn out of sight, so the side pane shows a Canvas the moment it opens (the
// user, 2026-11-08: the preview took a second, longest the first time). A chat's newest Canvas
// cards have theirs drawn ahead, a card the pointer or focus comes to at once, and a frame the
// pane lets go waits a while to be shown again. A frame moves between its hiding place and where
// it shows with `moveBefore`, which keeps its page; an iframe moved any other way loads again.
import { useQueryClient } from "@tanstack/react-query";
import { createContext, use, useEffect, useRef } from "react";
import type { CanvasView } from "../../../contract/generated";
import type { ShownCanvas } from "../../../preload/bridge";
import type { CanvasTheme } from "../../../shared/canvas-theme";
import { fileQuery } from "../../api/files";
import { type AtlasSources, useSources } from "../../api/sources";
import { appTheme } from "../../lib/app-theme";
import { type OneTimer, oneTimer } from "../../lib/timers";

/** The most frames kept drawn out of sight; the one used longest ago goes first. */
export const MOST_KEPT = 3;
/** How long a frame nothing holds or shows stays for the pane to show it again. */
export const KEEP_MS = 60_000;
/** How long a chat's cards settle before its newest Canvases are drawn ahead. */
export const SETTLE_MS = 300;

const FRAME_CLASS = "min-h-[70vh] w-full flex-1 rounded-[6px] bg-white shadow-lift";

/** A Canvas's read, shared by the pane and what draws it ahead. */
export const canvasQuery = (sources: AtlasSources, fileId: string) => ({
  queryKey: ["canvas", fileId],
  queryFn: () => sources.canvas(fileId),
});

/** One Canvas's frame, drawing one version in one theme. */
export interface Drawing {
  readonly canvasId: string;
  readonly fileId: string;
  readonly version: number;
  readonly theme: CanvasTheme;
  readonly frame: HTMLIFrameElement;
}

/** Where a drawing stands. */
interface State {
  loaded: boolean;
  /** Cards asking for it to be kept. */
  holds: number;
  shown: boolean;
  /** When it was last asked for or shown (`performance.now()`). */
  used: number;
  readonly heard: Set<() => void>;
  /** Its wait to be let go. */
  readonly letGo: OneTimer;
}

/** A Canvas a card asked to have drawn ahead. */
interface Wish {
  readonly draw: () => Promise<Drawing | null>;
  /** When its file was made: the newest are drawn. */
  readonly madeAt: number;
  started: boolean;
  withdrawn: boolean;
  release: (() => void) | undefined;
}

/** What a card holds while it is in a chat: `now` draws its Canvas at once, `withdraw` lets it go. */
export interface Ahead {
  now(): void;
  withdraw(): void;
}

export class CanvasFrames {
  private place: HTMLElement | null = null;
  /** Each Canvas's newest frame, by Canvas id. */
  private readonly kept = new Map<string, Drawing>();
  private readonly states = new WeakMap<HTMLIFrameElement, State>();
  private readonly drawing = new Map<string, Promise<Drawing>>();
  private wishes: Wish[] = [];
  private readonly settling = oneTimer();

  constructor(private readonly serve: (canvas: ShownCanvas) => Promise<string>) {}

  /** Where frames wait out of sight; with none, a frame is kept only while it shows. */
  hideIn(place: HTMLElement | null): void {
    this.place = place;
    if (place === null) for (const drawing of [...this.kept.values()]) this.letGo(drawing);
  }

  /** The frame drawing `canvas` in `theme`: the kept one when it draws this version or a newer
   * one, else a new one, which takes the place of the Canvas's older frame. */
  draw(canvas: CanvasView, theme: CanvasTheme): Promise<Drawing> {
    const kept = this.drawn(canvas, theme);
    if (kept) return Promise.resolve(kept);
    const key = `${canvas.canvas_id}/${canvas.file_id}/${theme}`;
    const drawing =
      this.drawing.get(key) ??
      this.serve({ fileId: canvas.file_id, module: canvas.module, theme })
        .then((url) => this.made(canvas, theme, url))
        .finally(() => this.drawing.delete(key));
    this.drawing.set(key, drawing);
    return drawing;
  }

  /** Keeps `drawing` past `KEEP_MS` until the answer is called. */
  hold(drawing: Drawing): () => void {
    const state = this.state(drawing);
    state.holds += 1;
    state.used = performance.now();
    state.letGo.cancel();
    return () => {
      state.holds -= 1;
      this.letGoLater(drawing);
    };
  }

  /** Shows `drawing` in `slot`, its page as it was drawn. Frames out of sight are drawn at the
   * size of the last place one showed in, so one shows without being laid out again. */
  show(drawing: Drawing, slot: HTMLElement): void {
    const state = this.state(drawing);
    state.shown = true;
    state.used = performance.now();
    state.letGo.cancel();
    this.move(drawing, slot);
    if (this.place && slot.clientWidth > 0) {
      this.place.style.width = `${slot.clientWidth}px`;
      this.place.style.height = `${slot.clientHeight}px`;
    }
  }

  /** Takes `drawing` out of sight again, kept a while unless a newer version took its place. */
  hide(drawing: Drawing): void {
    this.state(drawing).shown = false;
    if (this.place && this.kept.get(drawing.canvasId) === drawing) {
      this.move(drawing, this.place);
      this.letGoLater(drawing);
      this.trim();
    } else this.letGo(drawing);
  }

  /** Whether `drawing`'s page has loaded. */
  loaded(drawing: Drawing): boolean {
    return this.state(drawing).loaded;
  }

  /** Calls `heard` each time `drawing`'s page loads; answers the unsubscribe. */
  onLoad(drawing: Drawing, heard: () => void): () => void {
    const hearing = this.state(drawing).heard;
    hearing.add(heard);
    return () => hearing.delete(heard);
  }

  /** Asks for a card's Canvas, made at `madeAt`, to be drawn ahead: the newest `MOST_KEPT`
   * asked once a chat's cards settle, or this one at once on `now`. */
  ahead({ draw, madeAt }: Pick<Wish, "draw" | "madeAt">): Ahead {
    const wish: Wish = { draw, madeAt, started: false, withdrawn: false, release: undefined };
    this.wishes.push(wish);
    this.settling.start(SETTLE_MS, () => {
      const newest = [...this.wishes].sort((a, b) => b.madeAt - a.madeAt).slice(0, MOST_KEPT);
      for (const each of newest) this.start(each);
    });
    return {
      now: () => this.start(wish),
      withdraw: () => {
        wish.withdrawn = true;
        wish.release?.();
        this.wishes = this.wishes.filter((each) => each !== wish);
      },
    };
  }

  private start(wish: Wish): void {
    if (wish.started || wish.withdrawn) return;
    wish.started = true;
    wish.draw().then(
      (drawing) => {
        if (drawing && !wish.withdrawn) wish.release = this.hold(drawing);
      },
      () => undefined,
    );
  }

  private state(drawing: Drawing): State {
    const known = this.states.get(drawing.frame);
    if (known) return known;
    const state: State = {
      loaded: false,
      holds: 0,
      shown: false,
      used: performance.now(),
      heard: new Set(),
      letGo: oneTimer(),
    };
    this.states.set(drawing.frame, state);
    drawing.frame.addEventListener("load", () => {
      state.loaded = true;
      for (const heard of state.heard) heard();
    });
    return state;
  }

  /** The kept frame drawing `canvas` (this version or a newer one) in `theme`, if there is one. */
  drawn(canvas: CanvasView, theme: CanvasTheme): Drawing | undefined {
    const kept = this.kept.get(canvas.canvas_id);
    return kept && kept.theme === theme && kept.version >= canvas.version ? kept : undefined;
  }

  private made(canvas: CanvasView, theme: CanvasTheme, url: string): Drawing {
    // Another version may have been drawn meanwhile.
    const newer = this.drawn(canvas, theme);
    if (newer) return newer;
    const frame = document.createElement("iframe");
    frame.title = canvas.title;
    frame.setAttribute("sandbox", "allow-scripts");
    frame.className = FRAME_CLASS;
    frame.src = url;
    const drawing: Drawing = {
      canvasId: canvas.canvas_id,
      fileId: canvas.file_id,
      version: canvas.version,
      theme,
      frame,
    };
    this.state(drawing);
    const older = this.kept.get(canvas.canvas_id);
    this.kept.set(canvas.canvas_id, drawing);
    // An older frame on show stays until the pane moves on from it.
    if (older) this.letGo(older);
    if (this.place) {
      this.place.append(frame);
      this.letGoLater(drawing);
      this.trim();
    }
    return drawing;
  }

  private move(drawing: Drawing, into: HTMLElement): void {
    const { frame } = drawing;
    if (frame.parentElement === into) return;
    if (frame.isConnected && "moveBefore" in into) {
      into.moveBefore(frame, null);
      return;
    }
    // Inserted the old way, a frame loads again (or for the first time).
    this.state(drawing).loaded = false;
    into.append(frame);
  }

  private letGoLater(drawing: Drawing): void {
    const state = this.state(drawing);
    state.letGo.cancel();
    if (state.holds > 0 || state.shown) return;
    state.letGo.start(KEEP_MS, () => this.letGo(drawing));
  }

  /** Drops `drawing` unless it shows; one on show goes when it is hidden. */
  private letGo(drawing: Drawing): void {
    const state = this.state(drawing);
    state.letGo.cancel();
    if (this.kept.get(drawing.canvasId) === drawing) this.kept.delete(drawing.canvasId);
    if (!state.shown) drawing.frame.remove();
  }

  /** At most `MOST_KEPT` frames out of sight: the one used longest ago goes first. */
  private trim(): void {
    const hidden = [...this.kept.values()]
      .filter((drawing) => !this.state(drawing).shown)
      .sort((a, b) => this.state(a).used - this.state(b).used);
    for (const drawing of hidden.slice(0, Math.max(0, hidden.length - MOST_KEPT)))
      this.letGo(drawing);
  }
}

export const CanvasFramesContext = createContext<CanvasFrames>(
  new CanvasFrames((canvas) => window.atlas.canvases.serve(canvas)),
);

export const useCanvasFrames = (): CanvasFrames => use(CanvasFramesContext);

/** Where the window's Canvas frames wait out of sight: unseen and reachable by no pointer, key or
 * screen reader, yet each whole in the window (layered over one another), as Chromium draws no
 * frame placed outside it. */
export function KeptCanvasFrames() {
  const frames = useCanvasFrames();
  return (
    <div
      ref={(place) => {
        frames.hideIn(place);
        return () => frames.hideIn(null);
      }}
      aria-hidden="true"
      inert
      className="pointer-events-none fixed top-0 right-0 -z-10 h-screen w-[50vw] overflow-hidden opacity-0 [&>iframe]:absolute [&>iframe]:inset-0 [&>iframe]:h-full [&>iframe]:min-h-0"
    />
  );
}

/** Draws the Canvas `file` holds ahead while its card is in a chat (null: not a Canvas), so
 * Open preview shows it at once; answers what draws it now (the pointer or focus came to it). */
export function useCanvasAhead(file: { id: string; madeAt: number } | null): () => void {
  const frames = useCanvasFrames();
  const sources = useSources();
  const queries = useQueryClient();
  const ahead = useRef<Ahead | null>(null);
  const fileId = file?.id ?? null;
  const madeAt = file?.madeAt ?? 0;
  useEffect(() => {
    if (fileId === null) return;
    const asked = frames.ahead({
      madeAt,
      draw: async () => {
        // The pane reads the file before its Canvas.
        void queries.prefetchQuery(fileQuery(sources, fileId));
        const canvas = await queries.fetchQuery(canvasQuery(sources, fileId));
        return canvas ? frames.draw(canvas, appTheme()) : null;
      },
    });
    ahead.current = asked;
    return () => {
      asked.withdraw();
      ahead.current = null;
    };
  }, [frames, sources, queries, fileId, madeAt]);
  return () => ahead.current?.now();
}
