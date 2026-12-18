// Follows pointer entry, exit, outside clicks, Escape, and window blur for a collapsed panel that
// pops out on hover and folds back when the pointer leaves.
import {
  type PointerEvent as ReactPointerEvent,
  type RefObject,
  useEffect,
  useRef,
  useState,
} from "react";
import { useTimer } from "./timers";

const PEEK_OPEN_MS = 120;
const PEEK_CLOSE_MS = 180;

function holdsOpen(panel: HTMLElement | null): boolean {
  if (!panel) return false;
  if (panel.querySelector('[data-state="open"]')) return true;
  const active = document.activeElement;
  if (active instanceof HTMLInputElement && panel.contains(active)) return true;
  if (document.querySelector('[role="dialog"], [role="alertdialog"]')) return true;
  return false;
}

function pointerInside(rect: DOMRect, x: number, y: number): boolean {
  return x >= rect.left && x <= rect.right && y >= rect.top && y <= rect.bottom;
}

export function useHoverPeek(panelRef: RefObject<HTMLElement | null>, enabled: boolean) {
  const [peekingState, setPeekingState] = useState(false);
  const [seenEnabled, setSeenEnabled] = useState(enabled);
  if (seenEnabled !== enabled) {
    setSeenEnabled(enabled);
    if (peekingState) setPeekingState(false);
  }
  const peeking = enabled && peekingState;
  const insideRef = useRef(false);
  const suppressedRef = useRef(false);
  const wasEnabledRef = useRef(enabled);
  const openTimer = useTimer();
  const closeTimer = useTimer();

  useEffect(() => {
    const prev = wasEnabledRef.current;
    wasEnabledRef.current = enabled;
    if (!enabled) {
      openTimer.cancel();
      closeTimer.cancel();
      suppressedRef.current = false;
      return;
    }
    if (!prev && insideRef.current) suppressedRef.current = true;
  }, [closeTimer, enabled, openTimer]);

  useEffect(() => {
    if (!enabled) return;
    const onMove = (event: PointerEvent) => {
      if (event.pointerType === "touch") return;
      const panel = panelRef.current;
      if (!panel) return;
      const rect = panel.getBoundingClientRect();
      if (
        suppressedRef.current &&
        rect.width > 0 &&
        !pointerInside(rect, event.clientX, event.clientY)
      ) {
        suppressedRef.current = false;
        insideRef.current = false;
      }
      if (!peeking) return;
      if (holdsOpen(panel)) {
        closeTimer.cancel();
        return;
      }
      const inside =
        rect.width > 0
          ? pointerInside(rect, event.clientX, event.clientY)
          : event.target instanceof Node && panel.contains(event.target);
      if (inside) {
        insideRef.current = true;
        closeTimer.cancel();
      } else {
        insideRef.current = false;
        if (!closeTimer.armed()) {
          closeTimer.start(PEEK_CLOSE_MS, () => {
            if (!insideRef.current && !holdsOpen(panelRef.current)) setPeekingState(false);
          });
        }
      }
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    return () => window.removeEventListener("pointermove", onMove);
  }, [closeTimer, enabled, panelRef, peeking]);

  useEffect(() => {
    if (!peeking) return;
    const onDown = (event: PointerEvent) => {
      const target = event.target;
      if (target instanceof Node && panelRef.current?.contains(target)) return;
      if (
        target instanceof Element &&
        target.closest('[role="menu"], [role="dialog"], [role="alertdialog"]')
      )
        return;
      openTimer.cancel();
      closeTimer.cancel();
      insideRef.current = false;
      setPeekingState(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented || holdsOpen(panelRef.current)) return;
      event.preventDefault();
      openTimer.cancel();
      closeTimer.cancel();
      if (insideRef.current) suppressedRef.current = true;
      setPeekingState(false);
    };
    const onBlur = () => {
      if (holdsOpen(panelRef.current)) return;
      openTimer.cancel();
      closeTimer.cancel();
      insideRef.current = false;
      setPeekingState(false);
    };
    window.addEventListener("pointerdown", onDown);
    window.addEventListener("keydown", onKey);
    window.addEventListener("blur", onBlur);
    return () => {
      window.removeEventListener("pointerdown", onDown);
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("blur", onBlur);
    };
  }, [closeTimer, openTimer, panelRef, peeking]);

  const onPointerEnter = (event: ReactPointerEvent<HTMLElement>) => {
    if (event.pointerType === "touch") return;
    insideRef.current = true;
    closeTimer.cancel();
    if (!enabled || peeking || suppressedRef.current) return;
    openTimer.start(PEEK_OPEN_MS, () => {
      if (insideRef.current && !suppressedRef.current) setPeekingState(true);
    });
  };

  const onPointerLeave = (event: ReactPointerEvent<HTMLElement>) => {
    if (event.pointerType === "touch") return;
    insideRef.current = false;
    suppressedRef.current = false;
    openTimer.cancel();
    if (!peeking) return;
    closeTimer.start(PEEK_CLOSE_MS, () => {
      if (!insideRef.current && !holdsOpen(panelRef.current)) setPeekingState(false);
    });
  };

  const onPointerDown = () => {
    if (!peeking) openTimer.cancel();
  };

  const closePeek = () => {
    openTimer.cancel();
    closeTimer.cancel();
    setPeekingState(false);
  };

  return { peeking, closePeek, onPointerEnter, onPointerLeave, onPointerDown };
}

export type HoverPeek = ReturnType<typeof useHoverPeek>;
