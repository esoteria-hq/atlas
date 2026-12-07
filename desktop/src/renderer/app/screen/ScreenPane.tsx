// The Screen: the user's cloud computer live, while Atlas works in it.
import { useStore } from "@nanostores/react";
import { type RefObject, useEffect, useRef, useState } from "react";
import type { EngineClient } from "../../api";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { Screen, ScreenState } from "../../store/screen";
import { useTasks } from "../session/use-tasks";
import { TeachingButton } from "../teaching/TeachingPanel";
import { useScreenStream } from "./screen-stream";
import type { ScreenView } from "./screen-view";
import {
  clipWords,
  drawsScreen,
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
  return sessionId && drawsScreen(state) ? (
    <TeachingButton key={sessionId} engine={engine} sessionId={sessionId} onStart={started} />
  ) : null;
}

function useScreenDrawing(
  engine: EngineClient,
  screen: Screen,
  target: RefObject<HTMLDivElement | null>,
  active: boolean,
): { trouble: string | null; clipNote: string | null } {
  const state = useStore(screen.$screen);
  const [clipNote, setClipNote] = useState<string | null>(null);
  const onView = (view: ScreenView) => {
    view.setViewOnly(screen.$screen.get().holder !== "user");
    view.onClipped((way, typed, whole) => setClipNote(clipWords(way, typed, whole)));
  };
  const { problem, view } = useScreenStream(engine, screen, state, target, active, {
    shared: true,
    onView,
  });
  const [clippedUnder, setClippedUnder] = useState(state.holder);
  if (clippedUnder !== state.holder) {
    setClippedUnder(state.holder);
    setClipNote(null);
  }
  const trouble = screenTrouble(state, problem);
  if (trouble && clipNote) setClipNote(null);

  useEffect(() => view.current?.setViewOnly(state.holder !== "user"), [view, state.holder]);
  return { trouble, clipNote: trouble ? null : clipNote };
}

export function ScreenBody({
  engine,
  screen,
  expanded = false,
}: {
  engine: EngineClient;
  screen: Screen;
  expanded?: boolean;
}) {
  const state = useStore(screen.$screen);
  const target = useRef<HTMLDivElement>(null);
  const draws = drawsScreen(state);
  const { trouble, clipNote } = useScreenDrawing(engine, screen, target, draws);
  const words = placeWords(state.browser);
  if (!draws)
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
  const foot = trouble ?? clipNote ?? (state.holder === "user" ? words.userHolds : null);
  const route = routeWords(state);
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className={cn("bg-ink p-2", expanded ? "relative min-h-0 flex-1" : "flex-none")}>
        <div
          ref={target}
          data-holder={state.holder}
          className={cn(
            "bg-black",
            expanded ? "absolute inset-2" : "aspect-[16/10] w-full",
            state.holder === "user" && "outline-2 outline-offset-2 outline-grow",
          )}
        />
      </div>
      {(foot || route) && (
        <div className="flex flex-none items-baseline gap-3 border-t border-hair-2 px-3.5 py-2 text-faint text-ink-3">
          {foot && (
            <p role="status" className="m-0 min-w-0">
              {foot}
            </p>
          )}
          {route && <p className="m-0 ml-auto flex-none">{route}</p>}
        </div>
      )}
    </div>
  );
}

export function ScreenPane({ engine, screen }: { engine: EngineClient; screen: Screen }) {
  const state = useStore(screen.$screen);
  const target = useRef<HTMLDivElement>(null);
  const draws = drawsScreen(state);
  const { trouble, clipNote } = useScreenDrawing(engine, screen, target, state.showing && draws);
  const words = placeWords(state.browser);
  const status = draws ? (trouble ?? clipNote ?? state.text) : hiddenLine(state, words, trouble);
  const tasks = useTasks({ sessionId: state.sessionId }).data?.tasks ?? [];
  const waiting = tasks.some(
    (t) =>
      t.session_id === state.sessionId && t.status === "waiting" && t.wait_reason === "sign-in",
  );

  const route = routeWords(state);

  if (!state.showing) {
    const note = state.computer !== "ready" ? state.text : null;
    return state.available ? (
      <div className="screen-hidden">
        {note && (
          <p className="screen-note" role="status" aria-label="The cloud computer">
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
            {state.pageTitle ?? (draws ? "The cloud computer" : words.name)}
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
            <>
              {words.show && (
                <Button
                  type="button"
                  size="sm"
                  disabled={state.opening}
                  onClick={() => void screen.showBrowser()}
                >
                  {words.show}
                </Button>
              )}
              <Button
                type="button"
                size="sm"
                disabled={state.opening}
                onClick={() => void screen.takeOver(waiting)}
              >
                {words.takeOver}
              </Button>
            </>
          )}
          <Button type="button" variant="ghost" size="sm" onClick={screen.close}>
            Close
          </Button>
        </div>
      </header>
      {draws && <div ref={target} className="screen-view" data-holder={state.holder} />}
      {status && (
        <p className="screen-status" role="status">
          {status}
        </p>
      )}
      {route && <p className="screen-status">{route}</p>}
    </aside>
  );
}

function hiddenLine(
  { holder, watching, opening }: Pick<ScreenState, "holder" | "watching" | "opening">,
  words: PlaceWords,
  trouble: string | null,
) {
  if (trouble) return trouble;
  if (opening && words.opening) return words.opening;
  if (holder === "user") return words.userHolds;
  return (watching && words.watching) || words.atlasHolds;
}
