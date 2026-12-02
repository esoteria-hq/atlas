// The open chat's view keeper (FIX-SPEC-R6 S28, S29, S33): made once for the chat page, its frames
// let go when the chat changes or closes. What a view may ask is answered through the engine
// (a tool call, which the engine decides on), main (a link), the side pane (beside, S29) and the
// box (words, unsent, S33). Nothing here sends for the user.
import { useStore } from "@nanostores/react";
import { useEffect, useState } from "react";
import { $viewsOff, viewsShown } from "../../store/views-off";
import { answerOf, reason } from "../../api";
import type { EngineClient } from "../../../shared/engine-client";
import { DESKTOP_VERSION } from "../../../shared/client-version";
import { isRecord } from "../../../shared/narrow";
import type { McpAppCard } from "../../../contract/generated";
import { type SidePane, viewItem } from "../../store/side-pane";
import { CARD_MOST, type DisplayMode } from "./host-context";
import { createViewKeeper, type KeeperDeps, type ViewKeeper } from "./view-keeper";

export interface ChatViewsDeps {
  engine: EngineClient;
  /** The side pane a view moves into (S29). */
  pane: SidePane;
  /** Words a view offers go into the box, unsent, only if it is empty and open (S33). */
  offer(card: McpAppCard, text: string): boolean;
}

export function useChatViews(sessionId: string | null, deps: ChatViewsDeps): ViewKeeper {
  const [keeper] = useState(() => createViewKeeper(keeperDeps(deps)));
  // The keeper reads the newest deps, so the chat's renders never make a new one.
  useEffect(() => keeper.update(keeperDeps(deps)));
  useEffect(() => onViewOut(), []);
  // A connection's views switched off (S35): a pane showing one closes and its frames go.
  const off = useStore($viewsOff);
  const { pane } = deps;
  useEffect(() => {
    for (const card of keeper.cards())
      if (!viewsShown(off, card.server)) {
        if (pane.of(pane.$pane.get(), card.session_id).showing?.id === card.id)
          pane.close(card.session_id);
        void keeper.release(card.id);
      }
  }, [off, keeper, pane]);
  // Another chat, or the page gone: its frames are told and let go.
  useEffect(() => () => void keeper.releaseAll(), [keeper, sessionId]);
  return keeper;
}

function keeperDeps({ engine, pane, offer }: ChatViewsDeps): KeeperDeps {
  /** The display mode asks a view makes after a click (S29), with what the pane does for each. */
  const requestMode = (card: McpAppCard, mode: DisplayMode, said: number): DisplayMode => {
    const beside = pane.of(pane.$pane.get(), card.session_id).showing?.id === card.id;
    if (mode === "fullscreen") {
      // The user's act: their click in the view asked for more room.
      pane.open(card.session_id, viewItem(card));
      return "fullscreen";
    }
    if (beside && said <= CARD_MOST) {
      pane.close(card.session_id);
      return "inline";
    }
    return beside ? "fullscreen" : "inline";
  };
  return {
    version: DESKTOP_VERSION,
    callTool: (card, name, args) =>
      engine
        .once("mcp_app.call_tool", {
          card_id: card.id,
          name,
          // Plain JSON (`mcp-app-host`); the engine checks it against the tool's own schema.
          arguments: args,
          user_activated: true,
        })
        .then(answerOf),
    openLink: (url) => window.atlas.links.open(url),
    requestMode,
    offer,
    reason,
    // A view that does not fit a card starts as a row, offered to the pane, which takes it only
    // while empty and not closed by the user in this chat. It never starts expanded.
    revealed: (card, fits) => {
      if (!fits) pane.offer(card.session_id, viewItem(card));
    },
  };
}

/** Out (S31): main heard Escape twice inside a view's frame and kept the second; focus comes out
 * onto that view's card, or the pane's body, raised. The bridge's `views.onOut` is Builder A's
 * preload line (channel `views:out`, `main/view-keys.ts`); until it lands nothing listens. */
export function onViewOut(): () => void {
  const views: unknown = Reflect.get(window.atlas, "views");
  const listen = isRecord(views) ? views["onOut"] : undefined;
  if (typeof listen !== "function") return () => undefined;
  const stop: unknown = Reflect.apply(listen, views, [comeOut]);
  return typeof stop === "function"
    ? () => void Reflect.apply(stop, undefined, [])
    : () => undefined;
}

/** Puts focus on the card or pane body of the view that holds it now. */
export function comeOut(): void {
  const frame = document.activeElement;
  if (!(frame instanceof HTMLIFrameElement) || frame.dataset["view"] === undefined) return;
  frame.closest<HTMLElement>("[data-view-card], [data-view-body]")?.focus();
}
