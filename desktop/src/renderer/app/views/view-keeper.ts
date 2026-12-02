// The keeper of a chat's view frames (FIX-SPEC-R6 S28, S29, S32, S33). One `iframe` per card,
// made here and never by React, carrying `data-view="<card id>"`, so the same live frame moves
// between its card in the chat and the pane beside it (`moveBefore` keeps its page; any other
// move loads it again, and it is told its input and answer again). One window listener answers
// every kept frame, each message for the frame that sent it alone, through `mcp-app-host.ts`.
// The seal is unchanged: sandboxed to scripts and pointer lock, no `allow`, no referrer.
import { createContext, use, useSyncExternalStore } from "react";
import type { JsonValue, McpAppCard } from "../../../contract/generated";
import { after, type Cancel, every } from "../../lib/timers";
import { answer, type HostAction } from "../cards/mcp-app-host";
import {
  CARD_LEAST,
  CARD_MOST,
  contextChange,
  type DisplayMode,
  type ViewBox,
} from "./host-context";
import {
  ASK_IN_THE_CHAT_OPENING,
  DID_NOT_ANSWER_ENDING,
  NOT_DECIDED,
  viewLabel,
} from "./view-words";

/** How many tool calls one click in a view lets it make; another click gives it more. */
export const MOST_CALLS_PER_CLICK = 3;
/** How often a spent click is looked at, to see its activation run out. */
const WEAR_OFF_MS = 250;
/** A view that has not started this long after its page loaded has failed (S28). */
export const START_MS = 10_000;
/** After it says it is ready, how long a view's first height is waited for (S28). */
export const FIRST_SIZE_MS = 400;
/** No skeleton is drawn for a view that opens sooner than this (R29). */
export const SKELETON_MS = 300;
/** How long a view is given to answer its teardown (S28). */
export const TEARDOWN_MS = 300;
/** How long a held change waits for the user's yes (S32). */
export const HELD_MS = 10 * 60_000;
/** The box a view opens in before it says its height. */
export const FIRST_BOX = 160;
/** A frame's box changes settle this long before the view is told (S27). */
const SETTLE_MS = 100;

/** The one line Atlas says under a view (S32). */
export type ViewFoot =
  { kind: "refused"; text: string } | { kind: "no-answer"; text: string } | { kind: "waiting" };

export interface ViewState {
  phase: "loading" | "ready" | "failed";
  /** The loading box shows its skeleton (from SKELETON_MS on). */
  skeleton: boolean;
  /** The view's own height, as it last said it. */
  said: number;
  /** The card's height: what the view said, from CARD_LEAST to CARD_MOST. */
  height: number;
  mode: DisplayMode;
  listed: DisplayMode[];
  foot: ViewFoot | null;
  past: boolean;
  /** Decided when the view first shows (S29): it lists inline and is 420 px or less, so it is a
   * card; else it is a row in the chat, offered to the pane. Null until then. */
  fits: boolean | null;
}

/** A held change's outcome (views ask 31; needs Vivek: V43). */
export type HeldOutcome =
  { decided: "yes"; result: { [key: string]: JsonValue } } | { decided: "no" };

export interface KeeperDeps {
  version: string;
  callTool(
    card: McpAppCard,
    name: string,
    args: { [key: string]: JsonValue },
  ): Promise<{ result: { [key: string]: JsonValue }; pending?: { approval_id: string } }>;
  openLink(url: string): void;
  /** The view asked, after a click, for `mode`: the pane opens it beside or puts it back (S29).
   * Answers the mode it is in afterwards. */
  requestMode(card: McpAppCard, mode: DisplayMode, said: number): DisplayMode;
  /** The view asked to put words in the box (S33): true only if the box was empty and open. */
  offer(card: McpAppCard, text: string): boolean;
  /** What a view shares rides the next message (views ask 32, not yet on the list). */
  share?: (card: McpAppCard, text: string) => void;
  /** The held change's outcome, once the user decides (views ask 31; needs Vivek: V43). */
  held?: (approvalId: string) => Promise<HeldOutcome>;
  /** The reason a refused call gives, as words. */
  reason(error: unknown): string;
  /** The view showed for the first time; `fits` says where it starts (S29). */
  revealed?: (card: McpAppCard, fits: boolean) => void;
}

interface Kept {
  card: McpAppCard;
  frame: HTMLIFrameElement;
  state: ViewState;
  slot: HTMLElement | null;
  told: { mode: DisplayMode; box: ViewBox };
  running: boolean;
  spent: number;
  wearing: Cancel | null;
  timers: Set<Cancel>;
  watch: ResizeObserver | null;
  settle: Cancel | null;
  answers: Map<string | number, () => void>;
  /** The view has said it is ready since its page last loaded. */
  initialized: boolean;
  /** The start clock: cancelled once the view starts. */
  failing: Cancel | null;
  /** Its teardown has begun. */
  leaving: boolean;
  /** When its foot line was last said: a click before it does not take it away. */
  footAt: number;
}

/** The last height a page had in this window's life, for its next box while it loads. */
const lastHeights = new Map<string, number>();

const clampCard = (height: number) => Math.min(CARD_MOST, Math.max(CARD_LEAST, height));

export interface ViewKeeper {
  /** The card's frame, made once and kept; `url` is its served page. */
  keep(card: McpAppCard, url: string, past: boolean): HTMLIFrameElement;
  has(id: string): boolean;
  /** The cards whose frames are kept now. */
  cards(): McpAppCard[];
  /** Puts the frame in `slot`, in `mode`, and tells the view if its mode or box moved. */
  adopt(id: string, slot: HTMLElement, mode: DisplayMode): void;
  /** The slot is going: the frame leaves it if it is still there. */
  leave(id: string, slot: HTMLElement): void;
  state(id: string): ViewState | null;
  subscribe(id: string, heard: () => void): () => void;
  /** Takes the foot line away (a message was sent, or the user clicked in the view). */
  clearFoot(id?: string): void;
  /** Serves and loads the view again after it failed. */
  retry(id: string, url: string): void;
  /** Tells the view it is going, waits for its answer (TEARDOWN_MS at most), then removes it. */
  release(id: string): Promise<void>;
  /** Every frame, released at once (the chat closes). */
  releaseAll(): Promise<void>;
  /** The newest of what the chat page gives the keeper. */
  update(next: Partial<KeeperDeps>): void;
}

export function createViewKeeper(given: KeeperDeps): ViewKeeper {
  let deps = given;
  const kept = new Map<string, Kept>();
  const listeners = new Map<string, Set<() => void>>();
  let asked = 0;
  // Where a frame waits while no slot shows it: in the window, unseen and inert, so its page
  // lives on (a frame taken out of the window loads again when it comes back).
  let parking: HTMLElement | null = null;
  const park = (frame: HTMLIFrameElement) => {
    if (!parking || !parking.isConnected) {
      parking = document.createElement("div");
      parking.dataset["viewParking"] = "";
      parking.inert = true;
      parking.setAttribute("aria-hidden", "true");
      parking.style.cssText =
        "position:fixed;left:0;top:0;width:0;height:0;overflow:hidden;visibility:hidden";
      document.body.append(parking);
    }
    move(parking, frame);
  };
  const move = (into: HTMLElement, frame: HTMLIFrameElement) => {
    const slot = into as HTMLElement & { moveBefore?: (node: Node, child: Node | null) => void };
    if (typeof slot.moveBefore === "function" && frame.isConnected) slot.moveBefore(frame, null);
    else into.appendChild(frame);
  };

  const changed = (each: Kept, next: Partial<ViewState>) => {
    each.state = { ...each.state, ...next };
    for (const heard of listeners.get(each.card.id) ?? []) heard();
  };
  const post = (each: Kept, message: Record<string, unknown>) =>
    each.frame.contentWindow?.postMessage({ jsonrpc: "2.0", ...message }, "*");
  const timer = (each: Kept, ms: number, run: () => void) => {
    const cancel = after(ms, () => {
      each.timers.delete(cancel);
      run();
    });
    each.timers.add(cancel);
    return cancel;
  };
  const boxOf = (each: Kept): ViewBox => ({
    width: each.slot?.clientWidth ?? each.frame.clientWidth,
    height: each.slot?.clientHeight ?? each.frame.clientHeight,
  });
  const showFrame = (each: Kept) => {
    const { frame, state } = each;
    frame.style.visibility = state.phase === "ready" ? "visible" : "hidden";
    frame.style.height =
      state.mode === "fullscreen"
        ? "100%"
        : `${state.phase === "ready" ? state.height : boxHeight(each)}px`;
  };
  const boxHeight = (each: Kept) => lastHeights.get(each.card.page_id) ?? FIRST_BOX;
  const reveal = (each: Kept) => {
    if (each.state.phase !== "loading") return;
    const first = each.state.fits === null;
    const fits =
      each.state.fits ?? (each.state.listed.includes("inline") && each.state.said <= CARD_MOST);
    changed(each, { phase: "ready", skeleton: false, fits });
    each.frame.classList.add("animate-open");
    showFrame(each);
    // A box that moved while it loaded was not told then.
    tellBox(each);
    if (first) deps.revealed?.(each.card, fits);
  };
  const tellBox = (each: Kept) => {
    if (each.state.phase !== "ready") return;
    const now = { mode: each.state.mode, box: boxOf(each) };
    const change = contextChange(each.told, now);
    each.told = now;
    if (change) post(each, { method: "ui/notifications/host-context-changed", params: change });
  };
  const footOf = (text: string): ViewFoot | null =>
    text.startsWith(ASK_IN_THE_CHAT_OPENING)
      ? { kind: "refused", text }
      : text.endsWith(DID_NOT_ANSWER_ENDING)
        ? { kind: "no-answer", text }
        : null;

  const spend = (each: Kept) => {
    each.spent += 1;
    if (each.wearing === null)
      each.wearing = every(WEAR_OFF_MS, () => {
        if (navigator.userActivation?.isActive === true) return;
        each.spent = 0;
        each.wearing?.();
        each.wearing = null;
      });
  };
  const callTool = (
    each: Kept,
    id: string | number,
    name: string,
    args: { [key: string]: JsonValue },
  ) => {
    const refuse = (message: string) => post(each, { id, error: { code: -32000, message } });
    if (each.running) return refuse("The app's last call is still running");
    if (each.spent >= MOST_CALLS_PER_CLICK) return refuse("Click in the app again to do more");
    each.running = true;
    spend(each);
    void deps
      .callTool(each.card, name, args)
      .then(
        (answered) => {
          if (answered.pending) return hold(each, id, answered.pending.approval_id);
          post(each, { id, result: answered.result });
        },
        (error: unknown) => {
          const said = deps.reason(error);
          refuse(said);
          // Other refusals (too many, one running, not offered) go to the view only.
          const foot = footOf(said);
          if (foot) {
            each.footAt = performance.now();
            changed(each, { foot });
          }
        },
      )
      .finally(() => {
        each.running = false;
      });
  };
  /** A change held for the user's yes on Atlas's own card (views ask 31). */
  const hold = (each: Kept, id: string | number, approvalId: string) => {
    changed(each, { foot: { kind: "waiting" } });
    let done = false;
    const finish = (message: Record<string, unknown>) => {
      if (done) return;
      done = true;
      cancel();
      post(each, { id, ...message });
      if (each.state.foot?.kind === "waiting") changed(each, { foot: null });
    };
    const cancel = timer(each, HELD_MS, () =>
      finish({ error: { code: -32000, message: NOT_DECIDED } }),
    );
    void deps
      .held?.(approvalId)
      .then((outcome) =>
        outcome.decided === "yes"
          ? finish({ result: outcome.result })
          : finish({ error: { code: -32000, message: "The user said no to this change." } }),
      );
  };

  const act = (each: Kept, action: HostAction) => {
    switch (action.kind) {
      case "respond":
        return post(each, { id: action.id, result: action.result });
      case "reject":
        return post(each, { id: action.id, error: { code: action.code, message: action.message } });
      case "notify":
        return post(each, { method: action.method, params: action.params });
      case "listed":
        // Started: it is not failing any more.
        each.failing?.();
        each.failing = null;
        return changed(each, { listed: action.modes });
      case "initialized":
        each.initialized = true;
        timer(each, FIRST_SIZE_MS, () => reveal(each));
        return;
      case "resize": {
        const height = clampCard(action.height);
        lastHeights.set(each.card.page_id, height);
        changed(each, { said: action.height, height });
        if (each.state.phase === "loading" && each.initialized) reveal(each);
        return showFrame(each);
      }
      case "open-link":
        deps.openLink(action.url);
        return post(each, { id: action.id, result: {} });
      case "call-tool":
        return callTool(each, action.id, action.name, action.arguments);
      case "display-mode": {
        const mode = deps.requestMode(each.card, action.mode, each.state.said);
        return post(each, { id: action.id, result: { mode } });
      }
      case "offer":
        return deps.offer(each.card, action.text)
          ? post(each, { id: action.id, result: {} })
          : post(each, {
              id: action.id,
              error: { code: -32000, message: "The box has words in it already" },
            });
      case "share":
        deps.share?.(each.card, action.text);
        return post(each, { id: action.id, result: {} });
      case "answered":
        each.answers.get(action.id)?.();
        return;
      default: {
        const _exhaustive: never = action;
        return _exhaustive;
      }
    }
  };

  const heard = (event: MessageEvent<unknown>) => {
    if (event.source === null) return;
    for (const each of kept.values()) {
      if (event.source !== each.frame.contentWindow) continue;
      const clicked =
        navigator.userActivation?.isActive === true && document.activeElement === each.frame;
      const now = { mode: each.state.mode, box: boxOf(each) };
      for (const action of answer(event.data, {
        card: each.card,
        clicked,
        version: deps.version,
        mode: now.mode,
        box: now.box,
        listed: each.state.listed,
        past: each.state.past,
        shares: deps.share !== undefined,
      })) {
        // Listed only in the answer to `ui/initialize`, which tells the view its whole context.
        if (action.kind === "listed") each.told = now;
        act(each, action);
      }
      return;
    }
  };
  // A click in a view takes Atlas's foot line away: focus leaves the window for the frame.
  const blurred = () => {
    const at = performance.now();
    after(0, () => {
      for (const each of kept.values())
        if (
          document.activeElement === each.frame &&
          each.state.foot?.kind !== "waiting" &&
          each.footAt < at
        )
          changed(each, { foot: null });
    });
  };
  let listening = false;
  const listen = () => {
    if (listening) return;
    listening = true;
    window.addEventListener("message", heard);
    window.addEventListener("blur", blurred);
  };
  const unlisten = () => {
    if (!listening) return;
    listening = false;
    window.removeEventListener("message", heard);
    window.removeEventListener("blur", blurred);
  };

  const startLoading = (each: Kept, url: string) => {
    each.initialized = false;
    changed(each, { phase: "loading", skeleton: false, listed: [] });
    showFrame(each);
    timer(each, SKELETON_MS, () => {
      if (each.state.phase === "loading") changed(each, { skeleton: true });
    });
    const failed = () => {
      if (each.state.listed.length === 0) changed(each, { phase: "failed", skeleton: false });
    };
    each.frame.addEventListener(
      "load",
      () => {
        each.failing?.();
        each.failing = timer(each, START_MS, failed);
      },
      { once: true },
    );
    each.frame.src = url;
  };

  const release = async (id: string) => {
    const each = kept.get(id);
    if (!each || each.leaving) return;
    each.leaving = true;
    if (each.state.phase === "ready") {
      const request = `teardown-${++asked}`;
      await new Promise<void>((done) => {
        const cancel = after(TEARDOWN_MS, done);
        each.answers.set(request, () => {
          cancel();
          done();
        });
        post(each, { id: request, method: "ui/resource-teardown", params: {} });
      });
    }
    for (const cancel of each.timers) cancel();
    each.wearing?.();
    each.settle?.();
    each.watch?.disconnect();
    each.frame.remove();
    for (const heard of listeners.get(id) ?? []) heard();
    // Kept again while it was leaving, the view has a new frame under the same id.
    if (kept.get(id) === each) kept.delete(id);
    // A chat page makes its own keeper each time it mounts: one with no views leaves no listener.
    if (kept.size === 0) unlisten();
  };

  return {
    keep(card, url, past) {
      listen();
      const was = kept.get(card.id);
      // A view being torn down has heard it is going: kept again, it starts in a new frame.
      if (was && !was.leaving) {
        if (was.state.past !== past) changed(was, { past });
        return was.frame;
      }
      const frame = document.createElement("iframe");
      frame.title = viewLabel(card.server);
      frame.dataset["view"] = card.id;
      frame.setAttribute("sandbox", "allow-scripts allow-pointer-lock");
      frame.setAttribute("referrerpolicy", "no-referrer");
      // Under reduced motion the reveal is instant; under forced colours the frame keeps an edge.
      frame.className =
        "block w-full border-0 bg-paper-2 motion-reduce:animate-none forced-colors:outline forced-colors:outline-1";
      const each: Kept = {
        card,
        frame,
        state: {
          phase: "loading",
          skeleton: false,
          said: 0,
          height: FIRST_BOX,
          mode: "inline",
          listed: [],
          foot: null,
          past,
          fits: null,
        },
        slot: null,
        told: { mode: "inline", box: { width: 0, height: 0 } },
        running: false,
        spent: 0,
        wearing: null,
        timers: new Set(),
        watch: null,
        settle: null,
        answers: new Map(),
        initialized: false,
        failing: null,
        leaving: false,
        footAt: 0,
      };
      kept.set(card.id, each);
      startLoading(each, url);
      return frame;
    },
    has: (id) => kept.has(id),
    cards: () => [...kept.values()].map((each) => each.card),
    adopt(id, slot, mode) {
      const each = kept.get(id);
      if (!each) return;
      if (each.frame.parentElement !== slot) move(slot, each.frame);
      each.slot = slot;
      if (each.state.mode !== mode) changed(each, { mode });
      showFrame(each);
      each.watch?.disconnect();
      each.watch =
        typeof ResizeObserver === "undefined"
          ? null
          : new ResizeObserver(() => {
              each.settle?.();
              each.settle = after(SETTLE_MS, () => tellBox(each));
            });
      each.watch?.observe(slot);
      tellBox(each);
    },
    leave(id, slot) {
      const each = kept.get(id);
      if (!each || each.slot !== slot) return;
      each.slot = null;
      each.watch?.disconnect();
      if (!each.leaving) park(each.frame);
    },
    state: (id) => kept.get(id)?.state ?? null,
    subscribe(id, heard) {
      // Held by id, so a slot that asks before its frame is kept still hears it.
      const set = listeners.get(id) ?? new Set();
      listeners.set(id, set);
      set.add(heard);
      return () => {
        set.delete(heard);
        if (set.size === 0) listeners.delete(id);
      };
    },
    clearFoot(id) {
      for (const each of kept.values())
        if (
          (id === undefined || each.card.id === id) &&
          each.state.foot &&
          each.state.foot.kind !== "waiting"
        )
          changed(each, { foot: null });
    },
    retry(id, url) {
      const each = kept.get(id);
      if (!each) return;
      for (const cancel of each.timers) cancel();
      each.timers.clear();
      startLoading(each, url);
    },
    release,
    async releaseAll() {
      await Promise.all([...kept.keys()].map(release));
    },
    update(next) {
      deps = { ...deps, ...next };
    },
  };
}

/** The open chat's keeper (SessionPage provides it); none outside a chat. */
export const ViewKeeperContext = createContext<ViewKeeper | null>(null);
export const useViewKeeper = (): ViewKeeper | null => use(ViewKeeperContext);

/** One kept view's state, live; null until it is kept. */
export function useViewState(keeper: ViewKeeper | null, id: string): ViewState | null {
  return useSyncExternalStore(
    (heard) => keeper?.subscribe(id, heard) ?? (() => undefined),
    () => keeper?.state(id) ?? null,
  );
}
