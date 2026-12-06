// Drawing a cloud computer's screen into an element through the engine's /screen socket and noVNC.
import { type RefObject, useEffect, useRef, useState } from "react";
import { type EngineClient, reason } from "../../api";
import type { Screen } from "../../store/screen";
import type { openScreenView, ScreenView } from "./screen-view";
import { attempt } from "../../lib/attempt";
import { oneTimer } from "../../lib/timers";

const RECONNECT_MS = 2_000;

const loadScreenView = () => import("./screen-view");

interface Opened {
  socket: Awaited<ReturnType<EngineClient["screenSocket"]>>;
  openScreenView: typeof openScreenView;
}

async function openStream(
  engine: EngineClient,
  { sessionId, taskId }: { sessionId: string | null; taskId: string | null },
  draw: (opened: Opened) => void,
) {
  const { ticket } = await engine.request("screen.open", {
    wake: false,
    session_id: sessionId,
    task_id: taskId,
  });
  const socket = await engine.screenSocket(ticket);
  const { openScreenView } = await loadScreenView();
  draw({ socket, openScreenView });
}

/** `onView` must be stable across renders. Returns why it couldn't draw, until it does, and the
 * view drawing now. */
export function useScreenStream(
  engine: EngineClient,
  screen: Screen,
  of: { sessionId: string | null; taskId: string | null },
  target: RefObject<HTMLDivElement | null>,
  active: boolean,
  { shared, onView }: { shared: boolean; onView?: (view: ScreenView) => void },
): { problem: string | null; view: RefObject<ScreenView | null> } {
  const view = useRef<ScreenView | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const { sessionId, taskId } = of;

  useEffect(() => {
    if (!active) return;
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
        if (stopped || !socket || !target.current) return;
        drawn = openScreenView(target.current, socket.url, socket.protocols);
        drawn.onClosed(again);
        view.current = drawn;
        onView?.(drawn);
        if (shared && screen.$drawing.get() === mine) {
          mine = { sessionId, canvas: drawn.canvas };
          screen.$drawing.set(mine);
        }
        setProblem(null);
      };
      const done = await attempt(openStream(engine, { sessionId, taskId }, show));
      if (done.ok || stopped) return;
      setProblem(reason(done.error));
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
  }, [engine, screen, target, active, sessionId, taskId, shared, onView]);
  return { problem, view };
}
