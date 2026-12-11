// A countdown wait before an outbound batch or group send commits, registered with ⌘Z Undo.
import { useEffect, useRef, useState } from "react";
import { useTimer } from "../lib/timers";
import { dropUndo, pushUndo } from "./undo";

export interface UndoWait {
  count: number;
  at: number;
  waitMs: number;
}

export function useUndoWait() {
  const [pending, setPending] = useState<UndoWait | null>(null);
  const timer = useTimer();
  const undoKey = useRef<string | null>(null);

  const drop = () => {
    if (!undoKey.current) return;
    dropUndo(undoKey.current);
    undoKey.current = null;
  };

  const cancel = () => {
    timer.cancel();
    drop();
    setPending(null);
  };

  useEffect(() => () => drop(), []);

  const start = ({
    count,
    label,
    waitMs,
    commit,
  }: {
    count: number;
    label: string;
    waitMs: number;
    commit: () => void;
  }) => {
    if (waitMs <= 0) {
      commit();
      return;
    }
    const at = Date.now();
    drop();
    setPending({ count, at, waitMs });
    undoKey.current = pushUndo({
      label,
      until: at + waitMs,
      undo: cancel,
    });
    timer.start(waitMs, () => {
      drop();
      setPending(null);
      commit();
    });
  };

  return { pending, start, cancel };
}
