// The keeper of a chat's view frames: one `iframe` per card, made here and never by React.
// `moveBefore` moves a frame between card and pane keeping its page; any other move reloads it.
import { createContext, use, useSyncExternalStore } from "react";
import type { JsonValue, McpAppCard } from "../../../contract/generated";
import { after, type Cancel, every } from "../../lib/timers";
import { answer, clampAutoExpandHeight, type HostAction } from "../cards/mcp-app-host";
import { requestComposerPrefill } from "../cards/mcp-composer-prefill";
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
  fromView,
  NOT_DECIDED,
  viewLabel,
} from "./view-words";

export const MOST_CALLS_PER_CLICK = 3;
const WEAR_OFF_MS = 250;
export const START_MS = 10_000;
export const FIRST_SIZE_MS = 400;
export const SKELETON_MS = 300;
export const TEARDOWN_MS = 300;
export const HELD_MS = 10 * 60_000;
export const FIRST_BOX = 160;
const SETTLE_MS = 100;

export type ViewFoot =
  { kind: "refused"; text: string } | { kind: "no-answer"; text: string } | { kind: "waiting" };

export interface ViewState {
  phase: "loading" | "ready" | "failed";
  skeleton: boolean;
  said: number;
  height: number;
  autoExpand: boolean;
  mode: DisplayMode;
  listed: DisplayMode[];
  foot: ViewFoot | null;
  past: boolean;
  fits: boolean | null;
}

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
  requestMode(card: McpAppCard, mode: DisplayMode, said: number): DisplayMode;
  /** True only if the box was empty and open. */
  offer(card: McpAppCard, text: string): boolean;
  share?: (card: McpAppCard, text: string) => void;
  held?: (approvalId: string) => Promise<HeldOutcome>;
  reason(error: unknown): string;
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
  initialized: boolean;
  failing: Cancel | null;
  leaving: boolean;
  footAt: number;
}

const lastHeights = new Map<string, number>();

const clampCard = (height: number) => Math.min(CARD_MOST, Math.max(CARD_LEAST, height));

export interface ViewKeeper {
  keep(card: McpAppCard, url: string, past: boolean): HTMLIFrameElement;
  has(id: string): boolean;
  cards(): McpAppCard[];
  adopt(id: string, slot: HTMLElement, mode: DisplayMode): void;
  leave(id: string, slot: HTMLElement): void;
  state(id: string): ViewState | null;
  subscribe(id: string, heard: () => void): () => void;
  clearFoot(id?: string): void;
  retry(id: string, url: string): void;
  /** Tells the view it is going, waits for its answer (TEARDOWN_MS at most), then removes it. */
  release(id: string): Promise<void>;
  releaseAll(): Promise<void>;
  update(next: Partial<KeeperDeps>): void;
}

export function createViewKeeper(given: KeeperDeps): ViewKeeper {
  let deps = given;
  const kept = new Map<string, Kept>();
  const listeners = new Map<string, Set<() => void>>();
  let asked = 0;
  // An iframe taken out of the document reloads when it comes back, so an unshown frame is parked.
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
      each.state.fits ??
      (each.state.autoExpand ||
        (each.state.listed.includes("inline") && each.state.said <= CARD_MOST));
    changed(each, { phase: "ready", skeleton: false, fits });
    each.frame.classList.add("animate-open");
    showFrame(each);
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
        each.failing?.();
        each.failing = null;
        return changed(each, { listed: action.modes });
      case "initialized":
        each.initialized = true;
        timer(each, FIRST_SIZE_MS, () => reveal(each));
        return;
      case "resize": {
        const autoExpand = action.autoExpand === true;
        const height = autoExpand ? clampAutoExpandHeight(action.height) : clampCard(action.height);
        lastHeights.set(each.card.page_id, height);
        changed(each, {
          said: action.height,
          height,
          ...(autoExpand ? { autoExpand: true, fits: true } : {}),
        });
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
      case "offer": {
        const accepted = deps.offer(each.card, action.text);
        if (accepted) {
          requestComposerPrefill(each.card.session_id, action.text, fromView(each.card.server));
          if (action.id !== null) post(each, { id: action.id, result: {} });
          return;
        }
        if (action.id !== null) {
          post(each, {
            id: action.id,
            error: { code: -32000, message: "The box has words in it already" },
          });
        }
        return;
      }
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
        if (action.kind === "listed") each.told = now;
        act(each, action);
      }
      return;
    }
  };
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
    if (kept.get(id) === each) kept.delete(id);
    if (kept.size === 0) unlisten();
  };

  return {
    keep(card, url, past) {
      listen();
      const was = kept.get(card.id);
      if (was && !was.leaving) {
        if (was.state.past !== past) changed(was, { past });
        return was.frame;
      }
      const frame = document.createElement("iframe");
      frame.title = viewLabel(card.server);
      frame.dataset["view"] = card.id;
      frame.setAttribute("sandbox", "allow-scripts allow-pointer-lock");
      frame.setAttribute("referrerpolicy", "no-referrer");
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
          autoExpand: false,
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

/** The open chat's keeper; null outside a chat. */
export const ViewKeeperContext = createContext<ViewKeeper | null>(null);
export const useViewKeeper = (): ViewKeeper | null => use(ViewKeeperContext);

export function useViewState(keeper: ViewKeeper | null, id: string): ViewState | null {
  return useSyncExternalStore(
    (heard) => keeper?.subscribe(id, heard) ?? (() => undefined),
    () => keeper?.state(id) ?? null,
  );
}
