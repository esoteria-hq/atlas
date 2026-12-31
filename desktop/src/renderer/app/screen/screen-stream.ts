// Drawing where Atlas browses into an element through the engine's /screen socket: a cloud
// computer's desktop with noVNC, or Atlas's Chrome's page with the page view.
import { type RefObject, useEffect, useEffectEvent, useRef, useState } from "react";
import { type EngineClient, EngineError, reason } from "../../api";
import type { Screen } from "../../store/screen";
import type { openScreenView, ScreenView } from "./screen-view";
import type { Picture } from "./screen-words";
import { attempt } from "../../lib/attempt";
import { oneTimer } from "../../lib/timers";

const RECONNECT_MS = 2_000;

const loadView = (picture: Picture) =>
  picture === "page" ? import("./page-view") : import("./screen-view");

interface Opened {
  socket: Awaited<ReturnType<EngineClient["screenSocket"]>>;
  openScreenView: typeof openScreenView;
}

async function openStream(
  engine: EngineClient,
  { sessionId, taskId }: { sessionId: string | null; taskId: string | null },
  picture: Picture,
  draw: (opened: Opened) => void,
) {
  const { ticket } = await engine.request("screen.open", {
    wake: false,
    session_id: sessionId,
    task_id: taskId,
  });
  const socket = await engine.screenSocket(ticket);
  const { openScreenView } = await loadView(picture);
  draw({ socket, openScreenView });
}

/** The engine's own words for a picture it wouldn't give; anything else that went wrong on the way
 * (a socket, the drawing library) is said as what it means, never in its own words. */
function whyNot(error: unknown, picture: Picture): string {
  if (error instanceof EngineError) return reason(error);
  return picture === "page" ? "Can't reach Atlas's browser." : "Can't reach the cloud computer.";
}

/** Draws `picture` (nothing while null). Returns why it couldn't draw, until it does, the way to
 * try again now rather than in a moment, and the view drawing now. */
export function useScreenStream(
  engine: EngineClient,
  screen: Screen,
  of: { sessionId: string | null; taskId: string | null },
  target: RefObject<HTMLDivElement | null>,
  picture: Picture | null,
  {
    shared,
    onView,
    maxScale,
  }: { shared: boolean; onView?: (view: ScreenView) => void; maxScale?: number },
): { problem: string | null; tryAgain: () => void; view: RefObject<ScreenView | null> } {
  const view = useRef<ScreenView | null>(null);
  const notifyView = useEffectEvent((drawn: ScreenView) => {
    onView?.(drawn);
  });
  const [problem, setProblem] = useState<string | null>(null);
  const [turn, setTurn] = useState(0);
  const { sessionId, taskId } = of;

  useEffect(() => {
    if (!picture) return;
    let stopped = false;
    let drawn: ScreenView | null = null;
    const retry = oneTimer();
    let mine = { sessionId, canvas: null as HTMLCanvasElement | null };
    if (shared) screen.$drawing.set(mine);
    const again = () => {
      if (!stopped) retry.start(RECONNECT_MS, () => void draw());
    };
    const draw = async () => {
      const show = ({ socket, openScreenView }: Opened) => {
        if (stopped || !target.current) return;
        if (!socket) {
          again();
          return;
        }
        drawn?.disconnect();
        drawn = openScreenView(
          target.current,
          socket.url,
          socket.protocols,
          maxScale !== undefined ? { maxScale } : undefined,
        );
        drawn.onClosed(again);
        view.current = drawn;
        notifyView(drawn);
        if (shared && screen.$drawing.get() === mine) {
          mine = { sessionId, canvas: drawn.canvas };
          screen.$drawing.set(mine);
        }
        setProblem(null);
      };
      const done = await attempt(openStream(engine, { sessionId, taskId }, picture, show));
      if (done.ok || stopped) return;
      setProblem(whyNot(done.error, picture));
      again();
    };
    void draw();
    return () => {
      stopped = true;
      retry.cancel();
      drawn?.disconnect();
      view.current = null;
      if (screen.$drawing.get() === mine) screen.$drawing.set(null);
    };
  }, [engine, screen, target, picture, sessionId, taskId, shared, maxScale, turn]);
  return { problem, tryAgain: () => setTurn((was) => was + 1), view };
}
