// A card's Details: the fold its face's quiet fields open into above its keys (`CardFold`), and
// Details in place, one Escape folding it (GLOSSARY: Details).
import {
  createContext,
  type ReactNode,
  type RefObject,
  use,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { bringOpenedIntoView } from "../lib/scroll-into-view";
import { cn } from "../lib/utils";
import { Icon } from "./icon";
import { OpenLayer } from "./open-layer";

/** A card's fold for the fields that don't decide its yes (REDESIGN-R5 P4, FIX-SPEC-R5 R8): the
 * fields a face leaves out of sight (`Lines`' `atFold`) open into a panel above the card's keys,
 * and its Details key sits on the keys' line, left of them, so the fold costs the card no line. */
export interface CardFoldState {
  open: boolean;
  setOpen: (open: boolean) => void;
  /** Where folded fields are drawn: the card's foot, once it shows. */
  panel: HTMLElement | null;
  setPanel: (panel: HTMLElement | null) => void;
  /** How many field lists folded something away. */
  count: number;
  add: () => () => void;
  id: string;
}

export const CardFold = createContext<CardFoldState | null>(null);

export function CardFoldScope({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const [panel, setPanel] = useState<HTMLElement | null>(null);
  const [count, setCount] = useState(0);
  const add = () => {
    setCount((n) => n + 1);
    return () => setCount((n) => n - 1);
  };
  const id = useId();
  return <CardFold value={{ open, setOpen, panel, setPanel, count, add, id }}>{children}</CardFold>;
}

/** The exact request behind a card (GLOSSARY: Details): the app call, the command, the request
 * sent, folded until the user opens it. Its toggle is a button, so a keyboard and a screen reader
 * reach it by name and hear whether it is open. */
/** What a card keeps under Details at its foot's left, as an approval card's folded fields are
 * (R83): drawn into the foot's panel, which opens over the keys; with no foot to fold into, Details
 * in place. */
export function CardFolded({
  first = false,
  children,
}: {
  /** Drawn first under Details, above every other folded line (a figure's source, R131). */
  first?: boolean;
  children: ReactNode;
}) {
  const fold = use(CardFold);
  const add = fold?.add;
  const panel = fold?.panel ?? null;
  useEffect(() => (panel && add ? add() : undefined), [panel, add]);
  if (!panel) return <CardDetails>{children}</CardDetails>;
  return createPortal(
    <div className={cn("flex flex-col gap-1 pb-1 text-body", first && "order-first")}>
      {children}
    </div>,
    panel,
  );
}

export function CardDetails({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const foldId = useId();
  const key = useRef<HTMLButtonElement>(null);
  return (
    <div className="text-meta">
      {open && <DetailsLayer onClose={() => setOpen(false)} back={key} />}
      <button
        ref={key}
        type="button"
        aria-expanded={open}
        aria-controls={foldId}
        onClick={() => {
          setOpen(!open);
          if (!open) keepCardInView(key.current);
        }}
        className="flex w-fit items-center gap-1 text-ink-3 hover:text-ink-2"
      >
        Details
        <Icon
          name="down"
          size="s"
          className={cn(
            "flex-none transition-transform motion-reduce:transition-none",
            open && "rotate-180",
          )}
        />
      </button>
      <div id={foldId} hidden={!open} className="mt-2 flex flex-col gap-1 text-body">
        {children}
      </div>
    </div>
  );
}

/** R141 (G5): Details opening grows its card; the card is then brought into view by the same call
 * an opened card uses (R121 c), so its keys stay in view with 12 px clear under them. In a card
 * group's open letter (N3) that is the letter's own card: the whole group, taller than a short
 * window, would keep its top in view and leave the letter's keys below the foot. */
export function keepCardInView(key: HTMLElement | null): void {
  if (!key) return;
  bringOpenedIntoView(() =>
    key.closest("[data-letter]")
      ? key.closest<HTMLElement>("[data-card]")
      : (key.closest<HTMLElement>("[data-need]") ?? key.closest<HTMLElement>("[data-card]")),
  );
}

/** Details open is one open thing (Rule B, R131): one Escape folds it, before the card it sits in,
 * and focus goes back to its key (Rule C.5). */
export function DetailsLayer({
  onClose,
  back,
}: {
  onClose: () => void;
  back: RefObject<HTMLButtonElement | null>;
}) {
  return (
    <OpenLayer
      onClose={() => {
        onClose();
        back.current?.focus();
      }}
    >
      <span hidden />
    </OpenLayer>
  );
}
