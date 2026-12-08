// The Screen: the user's cloud computer live, while Atlas works in it.
import { useStore } from "@nanostores/react";
import { type RefObject, useEffect, useId, useRef, useState } from "react";
import type { EngineClient } from "../../api";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { Screen, ScreenState } from "../../store/screen";
import { useTasks } from "../session/use-tasks";
import { TeachingButton } from "../teaching/TeachingPanel";
import { BrowserBar, type GoRefusal } from "./BrowserBar";
import { useScreenStream } from "./screen-stream";
import type { NavAction, ScreenView, ShownPage } from "./screen-view";
import {
  clipWords,
  isCloudComputer,
  type Picture,
  pictureOf,
  type PlaceWords,
  placeWords,
  routeWords,
  screenTrouble,
} from "./screen-words";

function useTeachingStarted(screen: Screen): () => void {
  const sessionId = useStore(screen.$screen).sessionId;
  return () => {
    const current = screen.$screen.get();
    if (current.sessionId === sessionId && current.holder !== "user") {
      screen.$screen.set({ ...current, holder: "user" });
    }
  };
}

export function ScreenTeaching({ engine, screen }: { engine: EngineClient; screen: Screen }) {
  const state = useStore(screen.$screen);
  const sessionId = state.sessionId;
  const started = useTeachingStarted(screen);
  return sessionId && isCloudComputer(state) ? (
    <TeachingButton key={sessionId} engine={engine} sessionId={sessionId} onStart={started} />
  ) : null;
}

function ShowWindowKey({ screen }: { screen: Screen }) {
  const state = useStore(screen.$screen);
  const show = showOffered(state, placeWords(state.browser));
  return show ? (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      disabled={state.opening}
      onClick={() => void screen.showBrowser()}
    >
      {show.key}
    </Button>
  ) : null;
}

interface Drawing {
  trouble: string | null;
  note: string | null;
  press: (() => void) | undefined;
  page: ShownPage | null;
  nav: (action: NavAction, url?: string) => void;
  refusal: GoRefusal | null;
  closed: boolean;
  opening: string | null;
}

function useScreenDrawing(
  engine: EngineClient,
  screen: Screen,
  target: RefObject<HTMLDivElement | null>,
  picture: Picture | null,
  asked: boolean,
  browsingNow = false,
): Drawing {
  const state = useStore(screen.$screen);
  const words = placeWords(state.browser);
  const [clipNote, setClipNote] = useState<string | null>(null);
  const [closed, setClosed] = useState(false);
  const [page, setPage] = useState<ShownPage | null>(null);
  const [refusal, setRefusal] = useState<GoRefusal | null>(null);
  const [pressedWhileBusy, setPressedWhileBusy] = useState(false);
  const busy = (useTasks({ sessionId: state.sessionId }).data?.tasks ?? []).some(
    (task) => task.session_id === state.sessionId && task.status === "running",
  );
  const onView = (view: ScreenView) => {
    view.setViewOnly(screen.$screen.get().holder !== "user");
    view.onClipped((way, typed, whole) => setClipNote(clipWords(way, typed, whole)));
    view.onStatus((status) => setClosed(status.chrome === "closed"));
    view.onPage(setPage);
    view.onGoRefused((url) => setRefusal({ url }));
  };
  const { problem, view } = useScreenStream(engine, screen, state, target, picture, {
    shared: true,
    onView,
  });
  const [clippedUnder, setClippedUnder] = useState(state.holder);
  if (clippedUnder !== state.holder) {
    setClippedUnder(state.holder);
    setClipNote(null);
    setPressedWhileBusy(false);
  }
  const trouble = screenTrouble(state, problem);
  if (trouble && clipNote) setClipNote(null);

  useEffect(() => view.current?.setViewOnly(state.holder !== "user"), [view, state.holder]);
  const press =
    picture === "page" && state.holder !== "user"
      ? () => (busy ? setPressedWhileBusy(true) : void screen.takeOver(asked))
      : undefined;
  const busyNote = pressedWhileBusy && busy ? words.pressWhileBusy : null;
  const opening = closed && browsingNow && !trouble;
  const closedNote = closed && !opening ? words.closed : null;
  return {
    trouble,
    note: trouble ? null : (clipNote ?? busyNote ?? closedNote),
    press,
    page,
    nav: (action, url) => view.current?.nav(action, url),
    refusal,
    closed,
    opening: state.opening || opening ? words.opening : null,
  };
}

/** "Opening Atlas's browser…" over the page, the one place it is said: while Show's window opens,
 * and while Atlas browses and its Chrome isn't up yet. */
function OpeningCover({ opening }: { opening: string | null }) {
  return opening ? (
    <p
      role="status"
      className="absolute inset-0 m-0 grid place-items-center bg-paper-2 text-meta text-ink-3"
    >
      {opening}
    </p>
  ) : null;
}

function PageBody({
  engine,
  screen,
  asked,
  browsingNow,
}: {
  engine: EngineClient;
  screen: Screen;
  asked: boolean;
  browsingNow: boolean;
}) {
  const state = useStore(screen.$screen);
  const target = useRef<HTMLDivElement>(null);
  const whyId = useId();
  const { trouble, note, press, page, nav, refusal, closed, opening } = useScreenDrawing(
    engine,
    screen,
    target,
    "page",
    asked,
    browsingNow,
  );
  const words = placeWords(state.browser);
  const held = state.holder === "user";
  const foot =
    trouble ?? note ?? watchLine(state, words) ?? (closed || opening ? null : words.footWatching);
  const show = showOffered(state, words);
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <BrowserBar
        url={page?.url ?? state.pageUrl}
        held={held}
        canGoBack={page?.back ?? false}
        canGoForward={page?.forward ?? false}
        refusal={refusal}
        onNav={nav}
      />
      <div className="relative min-h-0 flex-1 overflow-hidden bg-paper-2">
        <div
          ref={target}
          data-holder={state.holder}
          aria-label={words.picture ?? undefined}
          onMouseDown={press}
          className={cn("absolute inset-0", held && "outline-2 -outline-offset-2 outline-grow")}
        />
        <OpeningCover opening={opening} />
      </div>
      <div className="flex flex-none items-baseline gap-3 border-t border-hair-2 px-3.5 py-2 text-faint text-ink-3">
        {foot && (
          <p role="status" className="m-0 min-w-0 flex-1">
            {foot}
          </p>
        )}
        {show && (
          <Button
            type="button"
            variant="link"
            className="ml-auto flex-none"
            title={show.why}
            aria-describedby={whyId}
            disabled={state.opening}
            onClick={() => void screen.showBrowser()}
          >
            {show.key}
          </Button>
        )}
        {show && (
          <span id={whyId} className="sr-only">
            {show.why}
          </span>
        )}
      </div>
    </div>
  );
}

/** `browsingNow`: Atlas is browsing right now, as the chat's entry is lit for it, and its
 * Chrome can start; only then does a closed Atlas's browser say it is opening. */
export function ScreenBody({
  engine,
  screen,
  expanded = false,
  asked = false,
  browsingNow = false,
}: {
  engine: EngineClient;
  screen: Screen;
  expanded?: boolean;
  asked?: boolean;
  browsingNow?: boolean;
}) {
  const state = useStore(screen.$screen);
  const picture = pictureOf(state);
  return picture === "page" ? (
    <PageBody engine={engine} screen={screen} asked={asked} browsingNow={browsingNow} />
  ) : (
    <DesktopBody engine={engine} screen={screen} expanded={expanded} asked={asked} />
  );
}

function DesktopBody({
  engine,
  screen,
  expanded,
  asked,
}: {
  engine: EngineClient;
  screen: Screen;
  expanded: boolean;
  asked: boolean;
}) {
  const state = useStore(screen.$screen);
  const target = useRef<HTMLDivElement>(null);
  const picture = pictureOf(state);
  const { trouble, note, press } = useScreenDrawing(engine, screen, target, picture, asked);
  const words = placeWords(state.browser);
  if (!picture)
    return (
      <div className="flex min-h-0 flex-1 flex-col">
        <p
          role="status"
          className="m-0 flex-none border-b border-hair-2 px-3.5 py-2 text-faint text-ink-3"
        >
          {hiddenLine(state, words, trouble)}
        </p>
      </div>
    );
  const foot = trouble ?? note ?? watchLine(state, words);
  const route = routeWords(state);
  const show = showOffered(state, words);
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className={cn("bg-ink p-2", expanded ? "relative min-h-0 flex-1" : "flex-none")}>
        <div
          ref={target}
          data-holder={state.holder}
          aria-label={words.picture ?? undefined}
          onMouseDown={press}
          className={cn(
            "bg-black",
            expanded ? "absolute inset-2" : "aspect-[16/10] w-full",
            state.holder === "user" && "outline-2 outline-offset-2 outline-grow",
          )}
        />
      </div>
      {(foot || route || show) && (
        <div
          className={cn(
            "flex flex-none items-baseline gap-x-3 gap-y-1 border-t border-hair-2 px-3.5 py-2 text-faint text-ink-3",
            show && "flex-wrap",
          )}
        >
          {foot && (
            <p role="status" className="m-0 min-w-0">
              {foot}
            </p>
          )}
          {route && <p className="m-0 ml-auto flex-none">{route}</p>}
          {show && (
            <p className="m-0 ml-auto flex-none">
              {show.why}{" "}
              <Button
                type="button"
                variant="link"
                disabled={state.opening}
                onClick={() => void screen.showBrowser()}
              >
                {show.key}
              </Button>
            </p>
          )}
        </div>
      )}
    </div>
  );
}

export function ScreenPane({ engine, screen }: { engine: EngineClient; screen: Screen }) {
  const state = useStore(screen.$screen);
  const target = useRef<HTMLDivElement>(null);
  const picture = pictureOf(state);
  const tasks = useTasks({ sessionId: state.sessionId }).data?.tasks ?? [];
  const waiting = tasks.some(
    (t) =>
      t.session_id === state.sessionId && t.status === "waiting" && t.wait_reason === "sign-in",
  );
  const { trouble, note, press, opening } = useScreenDrawing(
    engine,
    screen,
    target,
    state.showing ? picture : null,
    waiting,
  );
  const words = placeWords(state.browser);
  const status =
    picture === "page"
      ? (trouble ?? note ?? watchLine(state, words) ?? state.text)
      : picture
        ? (trouble ?? note ?? state.text)
        : hiddenLine(state, words, trouble);

  const route = routeWords(state);

  if (!state.showing) {
    const note = state.computer !== "ready" ? state.text : null;
    return state.available ? (
      <div className="screen-hidden">
        {note && (
          <p className="screen-note" role="status" aria-label={words.name}>
            {note}
          </p>
        )}
        <Button type="button" variant="soft" size="sm" onClick={screen.show}>
          Show the Screen
        </Button>
      </div>
    ) : null;
  }
  return (
    <aside aria-label="Screen" className="screen-pane">
      <header className="screen-head">
        <div className="min-w-0">
          <p className="screen-title">
            {state.pageTitle ?? (isCloudComputer(state) ? "The cloud computer" : words.name)}
          </p>
          {state.pageUrl && <p className="screen-url">{state.pageUrl}</p>}
        </div>
        <div className="screen-actions">
          <ScreenTeaching engine={engine} screen={screen} />
          {state.holder === "user" ? (
            <Button type="button" size="sm" onClick={() => void screen.handBack()}>
              Hand back
            </Button>
          ) : (
            <Button
              type="button"
              size="sm"
              disabled={state.opening}
              onClick={() => void screen.takeOver(waiting)}
            >
              {words.takeOver}
            </Button>
          )}
          <ShowWindowKey screen={screen} />
          <Button type="button" variant="ghost" size="sm" onClick={screen.close}>
            Close
          </Button>
        </div>
      </header>
      {picture && (
        <div className="relative">
          <div
            ref={target}
            className="screen-view"
            data-holder={state.holder}
            aria-label={words.picture ?? undefined}
            onMouseDown={press}
          />
          <OpeningCover opening={opening} />
        </div>
      )}
      {status && (
        <p className="screen-status" role="status">
          {status}
        </p>
      )}
      {route && <p className="screen-status">{route}</p>}
    </aside>
  );
}

type Watched = Pick<ScreenState, "holder" | "watching" | "inWindow">;

/** No second window while one is shown. */
function showOffered({ watching, inWindow }: Watched, words: PlaceWords) {
  return watching || inWindow ? null : words.showWindow;
}

function watchLine({ holder, watching, inWindow }: Watched, words: PlaceWords) {
  if (holder === "user") return (inWindow && words.heldInWindow) || words.userHolds;
  return (watching && words.watching) || null;
}

function hiddenLine(state: Watched, words: PlaceWords, trouble: string | null) {
  return trouble ?? watchLine(state, words) ?? words.atlasHolds;
}
