// A view beside the chat: the same live frame its card had, moved into the pane edge to edge.
import { useEffect, useRef } from "react";
import { useAskedCards } from "../../api/asked-cards";
import { Button } from "../../components/ui/button";
import { type PaneView, useSidePane, viewItem } from "../../store/side-pane";
import { newestOfKind } from "./live-views";
import { useViewKeeper, useViewState } from "./view-keeper";
import { ViewFoot } from "./ViewFoot";
import { ViewSlot, useServedView } from "./ViewCard";
import { GO_IN, OUT_OF_DATE, SHOW_NEWEST, viewLabel } from "./view-words";
import { actsOnReturn } from "../../components/fresh-press-guard";

export function ViewPane({ sessionId, item }: { sessionId: string | null; item: PaneView }) {
  const keeper = useViewKeeper();
  const pane = useSidePane();
  const cards = useAskedCards("mcp_app", sessionId);
  const card = cards.find((each) => each.id === item.id) ?? null;
  const newest = card ? newestOfKind(cards, card) : null;
  const past = !!card && !!newest && newest.id !== card.id;
  const state = useViewState(keeper, item.id);
  const newestThen = useRef(newest?.id ?? null);
  useEffect(() => {
    const was = newestThen.current;
    newestThen.current = newest?.id ?? null;
    if (newest && was === item.id && newest.id !== item.id)
      pane.replace(sessionId, item.id, viewItem(newest));
  }, [newest, item.id, pane, sessionId]);
  if (!keeper || !card?.page) return null;
  return (
    <div className="flex min-h-0 flex-1 flex-col bg-paper-2">
      <div
        role="group"
        tabIndex={0}
        {...actsOnReturn}
        data-view-body={card.id}
        aria-label={viewLabel(card.server)}
        aria-description={GO_IN}
        onKeyDown={(event) => {
          if (event.key !== "Enter" || event.target !== event.currentTarget) return;
          event.preventDefault();
          event.currentTarget.querySelector<HTMLIFrameElement>("iframe[data-view]")?.focus();
        }}
        className="flex min-h-0 flex-1 flex-col focus-visible:shadow-(--shadow-raise)"
      >
        <PaneFrame keeper={keeper} card={card} page={card.page} past={past} />
      </div>
      {!past && state?.foot && <ViewFoot foot={state.foot} server={card.server} />}
      {past && newest && (
        <div
          role="status"
          className="flex h-11 flex-none items-center gap-3 border-t border-hair-2 px-3 text-meta text-ink-2"
        >
          <span className="min-w-0 flex-1 truncate">{OUT_OF_DATE}</span>
          <Button variant="ghost" size="sm" onClick={() => pane.open(sessionId, viewItem(newest))}>
            {SHOW_NEWEST}
          </Button>
        </div>
      )}
    </div>
  );
}

function PaneFrame({
  keeper,
  card,
  page,
  past,
}: {
  keeper: NonNullable<ReturnType<typeof useViewKeeper>>;
  card: Parameters<typeof useServedView>[0];
  page: Parameters<typeof useServedView>[1];
  past: boolean;
}) {
  const served = useServedView(card, page);
  if (!served.data) return null;
  return (
    <ViewSlot
      keeper={keeper}
      card={card}
      url={served.data}
      mode="fullscreen"
      past={past}
      className="[&_iframe]:min-h-0 [&_iframe]:flex-1"
    />
  );
}
