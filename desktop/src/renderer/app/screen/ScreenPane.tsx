// The Screen: the rep's cloud computer live, while Atlas works in it. It asks the engine for a
// passive ticket (`screen.open`, never waking the machine), draws the stream, and on a dropped stream asks for a fresh ticket and
// draws again. In the side pane it keeps a compact display above blank space without repeating tool steps
// (`ScreenBody`); pages with no side pane (a meeting, a routine's result) show it with its own keys
// (`ScreenPane`). Both say which route its browser reaches sites by. Take over gives the user the
// mouse and keyboard; Hand back gives them back. With a self-hosted Atlas browsing in its own
// Chrome on the user's computer there is no screen to draw: the Screen asks for no ticket, names
// the page and says the browser runs hidden, and Take over shows that Chrome as a window of its own
// (`placeWords`).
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
  drawsScreen,
  pasteWords,
  type PlaceWords,
  placeWords,
  routeWords,
  screenTrouble,
} from "./screen-words";

/** A recording the user starts with Teach a task gives them the cloud computer's mouse and keys. */
function useTeachingStarted(screen: Screen): () => void {
  const sessionId = useStore(screen.$screen).sessionId;
  return () => {
    const current = screen.$screen.get();
    if (current.sessionId === sessionId && current.holder !== "user") {
      screen.$screen.set({ ...current, holder: "user" });
    }
  };
}

/** Teach a task records the cloud computer's screen: Atlas's Chrome has none, so it isn't offered
 * there. */
export function ScreenTeaching({ engine, screen }: { engine: EngineClient; screen: Screen }) {
  const state = useStore(screen.$screen);
  const sessionId = state.sessionId;
  const started = useTeachingStarted(screen);
  return sessionId && drawsScreen(state) ? (
    <TeachingButton key={sessionId} engine={engine} sessionId={sessionId} onStart={started} />
  ) : null;
}

/** Draws the followed session's cloud computer into `target` while `active`. `trouble` is what
 * stops the Screen working (`screenTrouble`); `pasteNote` says the user's last paste was too long
 * to type in full, until a paste fits, control changes hands or trouble appears, so a stale note
 * never stands in for a real problem or comes back after one. */
function useScreenDrawing(
  engine: EngineClient,
  screen: Screen,
  target: RefObject<HTMLDivElement | null>,
  active: boolean,
): { trouble: string | null; pasteNote: string | null } {
  const state = useStore(screen.$screen);
  const [pasteNote, setPasteNote] = useState<string | null>(null);
  const onView = (view: ScreenView) => {
    view.setViewOnly(screen.$screen.get().holder !== "user");
    view.onPasted((typed, whole) => setPasteNote(pasteWords(typed, whole)));
  };
  const { problem, view } = useScreenStream(engine, screen, state, target, active, {
    shared: true,
    onView,
  });
  // Control changing hands (a hand back, a fresh Take over) drops what the last paste said.
  const [pastedUnder, setPastedUnder] = useState(state.holder);
  if (pastedUnder !== state.holder) {
    setPastedUnder(state.holder);
    setPasteNote(null);
  }
  const trouble = screenTrouble(state, problem);
  if (trouble && pasteNote) setPasteNote(null);

  useEffect(() => view.current?.setViewOnly(state.holder !== "user"), [view, state.holder]);
  return { trouble, pasteNote: trouble ? null : pasteNote };
}

/** The compact Screen keeps its 16:10 shape; Expand fits the display to the available space. */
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
  const { trouble, pasteNote } = useScreenDrawing(engine, screen, target, draws);
  const words = placeWords(state.browser);
  if (!draws)
    return (
      <div className="flex min-h-0 flex-1 flex-col">
        <p
          role="status"
          className="m-0 flex-none border-b border-hair-2 px-3.5 py-2 text-faint text-ink-3"
        >
          {hiddenLine(state.holder, words, trouble)}
        </p>
      </div>
    );
  const foot = trouble ?? pasteNote ?? (state.holder === "user" ? words.userHolds : null);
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
  const { trouble, pasteNote } = useScreenDrawing(engine, screen, target, state.showing && draws);
  const words = placeWords(state.browser);
  const status = draws
    ? (trouble ?? pasteNote ?? state.text)
    : hiddenLine(state.holder, words, trouble);
  // Taking over while a task waits on a sign-in here makes Hand back carry it on, as "Sign in for
  // task" does.
  const tasks = useTasks({ sessionId: state.sessionId }).data?.tasks ?? [];
  const waiting = tasks.some(
    (t) =>
      t.session_id === state.sessionId && t.status === "waiting" && t.wait_reason === "sign-in",
  );

  const route = routeWords(state);

  if (!state.showing) {
    // Hidden, it still says what the rep would wait on: the cloud computer starting, a turn, or
    // why it can't wake.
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
            <Button type="button" size="sm" onClick={() => void screen.takeOver(waiting)}>
              {words.takeOver}
            </Button>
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

/** What the Screen says of Atlas's Chrome on this computer, which it can't draw: what stops it,
 * else hidden while Atlas holds it, or open in its own window while the user does. */
function hiddenLine(holder: ScreenState["holder"], words: PlaceWords, trouble: string | null) {
  return trouble ?? (holder === "user" ? words.userHolds : words.atlasHolds);
}
