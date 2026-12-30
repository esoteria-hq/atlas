// A page's box to talk to Atlas in. It is put away while Atlas is up in the sky, and unfolds round
// them when the user reaches for them: over the page, just under where Atlas was, or on Home in its
// own place (`here`). What was typed in it is kept while it is away.
import {
  Activity,
  createContext,
  type KeyboardEvent,
  type ReactNode,
  use,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { useStore } from "@nanostores/react";
import { oneTimer } from "../lib/timers";
import { cn } from "../lib/utils";
import { $boxHost, $boxOpen, $saysHost, openBox, waitToOpen } from "../store/atlas-box";
import { BoxStands } from "./orb/OrbSeat";
import { orbSpot } from "./orb/orb-air";

/** True under the shell, where Atlas is up in the sky; a page drawn on its own has its box open. */
export const UnderSky = createContext(false);

const GOES_MS = 170;
const WIDE = 600;
/** A sheet under this gives the box its whole width. */
const NARROW = 900;
const EDGE = 16;
/** Under the sun, so Atlas comes down into it. */
const DROP = 22;
/** Room under the box for what it answers. */
const LEAST_UNDER = 220;

/** Where the box unfolds: its seat straight under Atlas, kept inside the sheet. */
function spotIn(host: HTMLElement): { left: number; top: number; width: number } {
  const sheet = host.getBoundingClientRect();
  const orb = orbSpot();
  const width = sheet.width < NARROW ? sheet.width - EDGE * 2 : WIDE;
  const x = (orb?.x ?? sheet.left + sheet.width / 2) - sheet.left;
  const y = (orb?.y ?? sheet.top + 40) - sheet.top;
  return {
    width,
    left: Math.max(EDGE, Math.min(x - 27, sheet.width - width - EDGE)),
    top: Math.max(EDGE, Math.min(y + DROP, sheet.height - LEAST_UNDER)),
  };
}

function stand(box: HTMLElement, { left, top, width }: ReturnType<typeof spotIn>): void {
  box.style.left = `${left}px`;
  box.style.top = `${top}px`;
  box.style.width = `${width}px`;
}

/** Beside the sun: what the page's box is for, which a press opens. */
export function SayOpen({ words }: { words: string }) {
  return (
    <button type="button" data-raw="chip" onClick={openBox} className="say-open sun-say">
      <span className="min-w-0 truncate">{words}</span>
    </button>
  );
}

const FIELDS = "textarea:not([disabled]), input:not([type='hidden'], [disabled])";

/** Puts the box where Atlas is. It stands before the box's own seat, so its place is known by the
 * time the orb is called into it: called first, the orb set off for where the box was not yet. */
function Placed({ open, host }: { open: boolean; host: HTMLElement }) {
  const mark = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const box = mark.current?.parentElement;
    if (open && box) stand(box, spotIn(host));
  }, [open, host]);
  return <span ref={mark} hidden />;
}

export function AskFloat({
  says,
  answers,
  here = false,
  drafted = false,
  children,
}: {
  /** What floats beside Atlas with the box away, and stands under the box with it open. */
  says?: ReactNode;
  /** What was asked here and answered, under the box. */
  answers?: ReactNode;
  here?: boolean;
  /** Words or files stand in it unsent: a press elsewhere leaves it open. */
  drafted?: boolean;
  children: ReactNode;
}) {
  const host = useStore($boxHost);
  const beside = useStore($saysHost);
  const open = useStore($boxOpen);
  const [drawn, setDrawn] = useState(open);
  const box = useRef<HTMLDivElement>(null);
  if (open && !drawn) setDrawn(true);
  useEffect(() => waitToOpen(), []);
  useEffect(() => {
    if (open) return;
    const away = oneTimer();
    away.start(GOES_MS, () => setDrawn(false));
    return away.cancel;
  }, [open]);
  useLayoutEffect(() => {
    if (!open) return;
    box.current?.querySelector<HTMLElement>(FIELDS)?.focus({ preventScroll: true });
  }, [open]);
  useEffect(() => {
    if (!open || drafted) return;
    const elsewhere = (event: PointerEvent) => {
      const at = event.target;
      if (!(at instanceof Element) || box.current?.contains(at)) return;
      if (
        at.closest("[data-orb-air], [data-page-orb], [role='menu'], [role='dialog'], [data-toast]")
      )
        return;
      $boxOpen.set(false);
    };
    window.addEventListener("pointerdown", elsewhere, true);
    return () => window.removeEventListener("pointerdown", elsewhere, true);
  }, [open, drafted]);
  const keys = (event: KeyboardEvent) => {
    if (event.key !== "Escape" || event.defaultPrevented || event.nativeEvent.isComposing) return;
    event.preventDefault();
    event.stopPropagation();
    $boxOpen.set(false);
    document.querySelector<HTMLElement>("main")?.focus({ preventScroll: true });
  };
  const alone = !use(UnderSky);
  const shown = open || alone;
  const unfolded = (
    <Activity mode={drawn || alone ? "visible" : "hidden"}>
      <div
        ref={box}
        data-ask-float={here ? "here" : "over"}
        data-open={shown || undefined}
        inert={!shown}
        onKeyDown={keys}
        className={cn("ask-float", !here && !alone && "absolute")}
      >
        {!here && host && <Placed open={open} host={host} />}
        <BoxStands value={shown}>
          <div className="ask-float-box">{children}</div>
        </BoxStands>
        {!here && shown && says && <div className="ask-float-says">{says}</div>}
        {answers && <div className="ask-float-answers">{answers}</div>}
      </div>
    </Activity>
  );
  return (
    <>
      {here || alone ? unfolded : host && createPortal(unfolded, host)}
      {!here && !shown && beside && says && createPortal(says, beside)}
    </>
  );
}
