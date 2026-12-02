// A view in a chat (FIX-SPEC-R6 S28; GLOSSARY: MCP App card): the connected app's view under the
// reply that brought it, on Atlas's paper with Atlas's one head line over it, 96 to 420 px tall
// (a taller view scrolls inside its own frame). It opens hidden in a box until the view is ready,
// with no skeleton before 300 ms, and says plainly when it could not open. A card more than two
// screens from view mounts no frame until it is within two; the newest of a kind is live, older
// ones are rows, and only the chat's three newest live views mount frames (`live-views.ts`). The
// frame itself is the keeper's (`view-keeper.ts`), so it moves beside the chat unreloaded (S29).
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { McpAppCard, McpAppPage } from "../../../contract/generated";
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

/** How far beyond the screen a view starts mounting: two screens. */
const NEAR = "200% 0px 200% 0px";
/** Where the transcript's section, not `main`, scrolls (SessionMessages.tsx's 900 px line). */
const WIDE = "(min-width: 901px)";

/** The page a card's view shows, served sealed by main; one serve per frame (sealed-pages.ts). */
export function useServedView(card: McpAppCard, page: McpAppPage) {
  return useQuery({
    queryKey: ["mcp-app-frame", card.id],
    queryFn: () =>
      window.atlas.pages.serveApp(page.html, {
        connect: page.connect_domains,
        resource: page.resource_domains,
      }),
    staleTime: Infinity,
    gcTime: Infinity,
    retry: false,
  });
}

/** One view in a chat, once the engine has sent the page it shows. Beside the chat it is its
 * row, raised and current; a view that does not fit a card is a row from the start. */
export function ViewInChat({ shown }: { shown: McpAppShown }) {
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
  if (!shown.page || !keeper || !on) return null;
  const openBeside = () => pane.open(shown.session_id, viewItem(shown));
  return (
    <div ref={holder}>
      {asRow ? (
        <ViewRow
          server={shown.server}
          past={place === "past"}
          current={beside}
          onOpen={openBeside}
        />
      ) : (
        <NearView card={shown} page={shown.page} keeper={keeper} onOpenBeside={openBeside} />
      )}
    </div>
  );
}

/** When a card becomes its row (or back), the transcript is scrolled so its top stays where it
 * was (S29): the reader's place does not jump. */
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

/** Mounts the card's frame once it is within two screens of its own scroller, and keeps it from
 * then on (FIX-SPEC-VISUAL M-25). Exported for its test. */
export function NearView({
  card,
  page,
  keeper,
  onOpenBeside,
}: {
  card: McpAppCard;
  page: McpAppPage;
  keeper: ViewKeeper;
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
    // The root is the card's own nearest scroller: the transcript's section above 900 px, `main`
    // at 900 and under, else the window.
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
    // The transcript's own breakpoint (SessionMessages.tsx): across it the scroller changes, so it
    // is found anew.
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
        className="rounded-[10px] bg-paper-2 shadow-(--shadow-line)"
      >
        <div ref={holder} className="h-40" />
      </section>
    );
  return <CardView card={card} page={page} keeper={keeper} onOpenBeside={onOpenBeside} />;
}

function CardView({
  card,
  page,
  keeper,
  onOpenBeside,
}: {
  card: McpAppCard;
  page: McpAppPage;
  keeper: ViewKeeper;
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
      data-acts-on-return=""
      data-view-card={card.id}
      onFocus={() => setRaised(true)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setRaised(false);
      }}
      onKeyDown={(event) => {
        // In: Return on the card's surface puts focus in its view (S31).
        if (event.key !== "Enter" || event.target !== event.currentTarget) return;
        event.preventDefault();
        surface.current?.querySelector<HTMLIFrameElement>("iframe[data-view]")?.focus();
      }}
      className={cn(
        "flex flex-col overflow-hidden rounded-[10px] bg-paper-2 shadow-(--shadow-line) forced-colors:outline forced-colors:outline-1",
        raised && "raise",
      )}
    >
      <ViewHead server={card.server} raised={raised} onOpenBeside={onOpenBeside} />
      {failed ? (
        <ViewFailed
          card={card}
          servedError={served.isError ? served.error : null}
          onRetry={() =>
            // Served again, not the kept address: main may have dropped that page (sealed-pages.ts).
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

/** Where a kept frame shows: adopts it before paint and lets it go when the slot goes. While it
 * loads, its box shows the skeleton from 300 ms on. */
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
      className={cn("relative", mode === "fullscreen" && "flex min-h-0 flex-1 flex-col", className)}
    >
      <div ref={slot} className={cn(mode === "fullscreen" && "flex min-h-0 flex-1 flex-col")} />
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
  // Main's own message, when it says the view shows only on the user's computer, stays as it is.
  const own =
    servedError instanceof Error && servedError.message.includes("your computer")
      ? servedError.message
      : null;
  // Out of reach, Try again waits as every key does (R191, 2d3a49ead).
  const waits = useKeysWait();
  return (
    <div role="status" className="flex min-h-24 flex-col items-start gap-2 px-3 pb-3">
      <p className="m-0 text-body text-ink-2">{own ?? couldNotOpen(card.server)}</p>
      {!own && (
        <Button variant="ghost" size="sm" disabled={waits} onClick={onRetry}>
          {TRY_AGAIN}
        </Button>
      )}
    </div>
  );
}
