// The open chat's view keeper, made once for the chat page and let go when the chat changes.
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
  pane: SidePane;
  offer(card: McpAppCard, text: string): boolean;
}

export function useChatViews(sessionId: string | null, deps: ChatViewsDeps): ViewKeeper {
  const [keeper] = useState(() => createViewKeeper(keeperDeps(deps)));
  useEffect(() => keeper.update(keeperDeps(deps)));
  useEffect(() => onViewOut(), []);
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
  useEffect(() => () => void keeper.releaseAll(), [keeper, sessionId]);
  return keeper;
}

function keeperDeps({ engine, pane, offer }: ChatViewsDeps): KeeperDeps {
  const requestMode = (card: McpAppCard, mode: DisplayMode, said: number): DisplayMode => {
    const beside = pane.of(pane.$pane.get(), card.session_id).showing?.id === card.id;
    if (mode === "fullscreen") {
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
          arguments: args,
          user_activated: true,
        })
        .then(answerOf),
    openLink: (url) => window.atlas.links.open(url),
    requestMode,
    offer,
    reason,
    revealed: (card, fits) => {
      if (!fits) pane.offer(card.session_id, viewItem(card));
    },
  };
}

export function onViewOut(): () => void {
  const views: unknown = Reflect.get(window.atlas, "views");
  const listen = isRecord(views) ? views["onOut"] : undefined;
  if (typeof listen !== "function") return () => undefined;
  const stop: unknown = Reflect.apply(listen, views, [comeOut]);
  return typeof stop === "function"
    ? () => void Reflect.apply(stop, undefined, [])
    : () => undefined;
}

export function comeOut(): void {
  const frame = document.activeElement;
  if (!(frame instanceof HTMLIFrameElement) || frame.dataset["view"] === undefined) return;
  frame.closest<HTMLElement>("[data-view-card], [data-view-body]")?.focus();
}
