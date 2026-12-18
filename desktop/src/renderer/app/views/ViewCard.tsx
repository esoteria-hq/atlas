// A view in a chat: the connected app's view under the reply that brought it, on Atlas's paper with
// Atlas's one head line over it, 96 to 420 px tall (a taller view scrolls inside its own frame). It
// opens hidden in a box until the view is ready, with no skeleton before 300 ms, and says plainly
// when it could not open. A card more than two screens from view mounts no frame until it is within
// two; the newest of a kind is live, older ones are rows, and only the chat's three newest live
// views mount frames (`live-views.ts`). The frame itself is the keeper's (`view-keeper.ts`), so it
// moves beside the chat unreloaded.
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { McpAppCard, McpAppPage } from "../../../contract/generated";
import { APPS_ON_YOUR_COMPUTER } from "../../../shared/app-views";
import { isRecord } from "../../../shared/narrow";
import { useAskedCards, type McpAppShown } from "../../api/asked-cards";
import { Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useSidePane, viewItem } from "../../store/side-pane";
import { useKeysWait } from "../../store/reach";
import { useViewsShown } from "../../store/views-off";
import type { DisplayMode } from "./host-context";
import { liveViews } from "./live-views";
import { useViewKeeper, useViewState, type ViewKeeper } from "./view-keeper";
import { ViewFoot } from "./ViewFoot";
import { ViewHead } from "./ViewHead";
import { ViewRow } from "./ViewRow";
import { couldNotOpen, GO_IN, openingView, TRY_AGAIN, viewLabel } from "./view-words";
import { actsOnReturn } from "../../components/fresh-press-guard";

const NEAR = "200% 0px 200% 0px";
const WIDE = "(min-width: 901px)";

function isHelperBubbledCard(card: McpAppCard, fromHelper?: boolean): boolean {
  if (fromHelper === true) return true;
  if (card.tool_call_id.startsWith("helper:")) return true;
  if ("source_helper" in card && Boolean((card as { source_helper?: unknown }).source_helper))
    return true;
  const meta = isRecord(card.tool_result) ? card.tool_result["_meta"] : undefined;
  return isRecord(meta) && Boolean(meta["source_helper"]);
}

export function useServedView(card: McpAppCard, page: McpAppPage) {
  return useQuery({
    queryKey: ["mcp-app-frame", card.id],
    queryFn: () => {
      const origins = {
        connect: page.connect_domains,
        resource: page.resource_domains,
        ...(window.atlas.platform === "web" ? { cardId: card.id } : {}),
      };
      return window.atlas.pages.serveApp(page.html, origins);
    },
    staleTime: Infinity,
    gcTime: Infinity,
    retry: false,
  });
}

export function ViewInChat({ shown, fromHelper }: { shown: McpAppShown; fromHelper?: boolean }) {
  const keeper = useViewKeeper();
  const pane = useSidePane();
  const paneState = useStore(pane.$pane);
  const all = useAskedCards("mcp_app", shown.session_id);
  const state = useViewState(keeper, shown.id);
  const place = liveViews(all.length > 0 ? all : [shown]).get(shown.id) ?? "frame";
  const beside = pane.of(paneState, shown.session_id).showing?.id === shown.id;
  const on = useViewsShown(shown.server);
  const asRow = beside || place !== "frame" || state?.fits === false;
  const holder = useKeptTop(asRow);
  const helper = isHelperBubbledCard(shown, fromHelper);
  if (!shown.page || !keeper || !on) return null;
  const openBeside = () => pane.open(shown.session_id, viewItem(shown));
  return (
    <div ref={holder} className="w-full">
      {asRow ? (
        <ViewRow
          server={shown.server}
          past={place === "past"}
          current={beside}
          fromHelper={helper}
          onOpen={openBeside}
        />
      ) : (
        <NearView
          card={shown}
          page={shown.page}
          keeper={keeper}
          fromHelper={helper}
          onOpenBeside={openBeside}
        />
      )}
    </div>
  );
}

function useKeptTop(asRow: boolean) {
  const holder = useRef<HTMLDivElement>(null);
  const top = useRef<number | null>(null);
  const was = useRef(asRow);
  useLayoutEffect(() => {
    const at = holder.current;
    if (!at) return;
    const now = at.getBoundingClientRect().top;
    if (was.current !== asRow && top.current !== null) {
      const scroller = scrollParent(at);
      if (scroller) scroller.scrollTop += now - top.current;
    }
    was.current = asRow;
    top.current = at.getBoundingClientRect().top;
  });
  return holder;
}

function scrollParent(from: HTMLElement): HTMLElement | null {
  for (let at = from.parentElement; at; at = at.parentElement) {
    const overflow = getComputedStyle(at).overflowY;
    if (overflow === "auto" || overflow === "scroll") return at;
  }
  return null;
}

export function NearView({
  card,
  page,
  keeper,
  fromHelper = false,
  onOpenBeside,
}: {
  card: McpAppCard;
  page: McpAppPage;
  keeper: ViewKeeper;
  fromHelper?: boolean;
  onOpenBeside: () => void;
}) {
  const holder = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(
    () => keeper.has(card.id) || typeof IntersectionObserver === "undefined",
  );
  useEffect(() => {
    const el = holder.current;
    if (near || !el) return;
    let watch: IntersectionObserver | null = null;
    const observe = () => {
      watch?.disconnect();
      watch = new IntersectionObserver(
        (entries) => {
          if (entries.some((entry) => entry.isIntersecting)) setNear(true);
        },
        { root: scrollParent(el), rootMargin: NEAR },
      );
      watch.observe(el);
    };
    observe();
    const wide = typeof window.matchMedia === "function" ? window.matchMedia(WIDE) : null;
    wide?.addEventListener?.("change", observe);
    return () => {
      wide?.removeEventListener?.("change", observe);
      watch?.disconnect();
    };
  }, [near]);
  if (!near)
    return (
      <section
        aria-label={viewLabel(card.server)}
        className="w-full rounded-[14px] bg-paper-2 shadow-(--shadow-card)"
      >
        <div ref={holder} className="h-40" />
      </section>
    );
  return (
    <CardView
      card={card}
      page={page}
      keeper={keeper}
      fromHelper={fromHelper}
      onOpenBeside={onOpenBeside}
    />
  );
}

function CardView({
  card,
  page,
  keeper,
  fromHelper = false,
  onOpenBeside,
}: {
  card: McpAppCard;
  page: McpAppPage;
  keeper: ViewKeeper;
  fromHelper?: boolean;
  onOpenBeside: () => void;
}) {
  const served = useServedView(card, page);
  const state = useViewState(keeper, card.id);
  const [raised, setRaised] = useState(false);
  const surface = useRef<HTMLElement>(null);
  const failed = served.isError || state?.phase === "failed";
  return (
    <section
      ref={surface}
      aria-label={viewLabel(card.server)}
      aria-description={GO_IN}
      role="group"
      tabIndex={0}
      {...actsOnReturn}
      data-view-card={card.id}
      onFocus={() => setRaised(true)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setRaised(false);
      }}
      onKeyDown={(event) => {
        if (event.key !== "Enter" || event.target !== event.currentTarget) return;
        event.preventDefault();
        surface.current?.querySelector<HTMLIFrameElement>("iframe[data-view]")?.focus();
      }}
      className={cn(
        "flex w-full flex-col overflow-hidden rounded-[14px] bg-paper-2 shadow-(--shadow-card) forced-colors:outline forced-colors:outline-1",
        raised && "raise",
      )}
    >
      <ViewHead
        server={card.server}
        raised={raised}
        fromHelper={fromHelper}
        onOpenBeside={onOpenBeside}
      />
      {failed ? (
        <ViewFailed
          card={card}
          servedError={served.isError ? served.error : null}
          onRetry={() =>
            void served.refetch().then((again) => {
              if (again.isSuccess && keeper.has(card.id)) keeper.retry(card.id, again.data);
            })
          }
        />
      ) : served.data ? (
        <ViewSlot keeper={keeper} card={card} url={served.data} mode="inline" />
      ) : null}
      {!failed && state?.foot && <ViewFoot foot={state.foot} server={card.server} />}
      {!failed && state?.phase !== "ready" && (
        <span role="status" className="sr-only">
          {openingView(card.server)}
        </span>
      )}
    </section>
  );
}

export function ViewSlot({
  keeper,
  card,
  url,
  mode,
  past = false,
  className,
}: {
  keeper: ViewKeeper;
  card: McpAppCard;
  url: string;
  mode: DisplayMode;
  past?: boolean;
  className?: string;
}) {
  const slot = useRef<HTMLDivElement>(null);
  const state = useViewState(keeper, card.id);
  useLayoutEffect(() => {
    const into = slot.current;
    if (!into) return;
    keeper.keep(card, url, past);
    keeper.adopt(card.id, into, mode);
    return () => keeper.leave(card.id, into);
  }, [keeper, card, url, mode, past]);
  const loading = state?.phase !== "ready";
  return (
    <div
      className={cn(
        "relative w-full",
        mode === "fullscreen" && "flex min-h-0 flex-1 flex-col",
        className,
      )}
    >
      <div
        ref={slot}
        className={cn("w-full", mode === "fullscreen" && "flex min-h-0 flex-1 flex-col")}
      />
      {loading && state?.skeleton && (
        <div aria-hidden="true" className="absolute inset-0 overflow-hidden p-3">
          <Skeleton rows={2} />
        </div>
      )}
    </div>
  );
}

function ViewFailed({
  card,
  servedError,
  onRetry,
}: {
  card: McpAppCard;
  servedError: unknown;
  onRetry: () => void;
}) {
  const needsTheApp = servedError instanceof Error && servedError.message === APPS_ON_YOUR_COMPUTER;
  const waits = useKeysWait();
  return (
    <div role="status" className="flex min-h-24 flex-col items-start gap-2 px-3 pb-3">
      <p className="m-0 text-body text-ink-2">
        {needsTheApp ? APPS_ON_YOUR_COMPUTER : couldNotOpen(card.server)}
      </p>
      {!needsTheApp && (
        <Button variant="ghost" size="sm" disabled={waits} onClick={onRetry}>
          {TRY_AGAIN}
        </Button>
      )}
    </div>
  );
}
