// A card's Details: the fold its face's quiet fields open into above its keys (`CardFold`), and
// Details in place, one Escape folding it.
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
import { PRESS_ROOM } from "./ui/press-room";

/** A card's fold for the fields that don't decide its yes: they open into a panel above the card's
 * keys, and its Details key sits on the keys' line. */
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

/** The exact request behind a card: the app call, the command, the request
 * sent, folded until the user opens it. Its toggle is a button, so a keyboard and a screen reader
 * reach it by name and hear whether it is open. */
/** What a card keeps under Details at its foot's left, as an approval card's folded fields are
 * drawn into the foot's panel, which opens over the keys; with no foot to fold into, Details
 * in place. */
export function CardFolded({
  first = false,
  children,
}: {
  /** Drawn first under Details, above every other folded line. */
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

/** The one Details of a card with no keys left (`CardFoot` has its own): what its parts fold away
 * opens here, under one key. */
export function CardFoldEnd() {
  const fold = use(CardFold);
  const key = useRef<HTMLButtonElement>(null);
  if (!fold) return null;
  const { open, setOpen, setPanel, count, id } = fold;
  return (
    <div className={cn("text-meta", count === 0 && "hidden")}>
      {open && <DetailsLayer onClose={() => setOpen(false)} back={key} />}
      {count > 0 && (
        <DetailsKey
          ref={key}
          open={open}
          controls={id}
          onToggle={() => {
            setOpen(!open);
            if (!open) keepCardInView(key.current);
          }}
        >
          Details
        </DetailsKey>
      )}
      <div ref={setPanel} id={id} hidden={!open} className="mt-2 flex flex-col gap-1 text-body" />
    </div>
  );
}

function DetailsKey({
  ref,
  open,
  controls,
  onToggle,
  children,
}: {
  ref: RefObject<HTMLButtonElement | null>;
  open: boolean;
  controls: string;
  onToggle: () => void;
  children: ReactNode;
}) {
  return (
    <button
      ref={ref}
      type="button"
      aria-expanded={open}
      aria-controls={controls}
      onClick={onToggle}
      className={cn(PRESS_ROOM, "flex w-fit items-center gap-1 text-ink-3 hover:text-ink-2")}
    >
      {children}
      <Icon
        name="down"
        size="s"
        className={cn(
          "flex-none transition-transform motion-reduce:transition-none",
          open && "rotate-180",
        )}
      />
    </button>
  );
}

export function CardDetails({
  label = "Details",
  children,
}: {
  label?: string;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const foldId = useId();
  const key = useRef<HTMLButtonElement>(null);
  return (
    <div className="text-meta">
      {open && <DetailsLayer onClose={() => setOpen(false)} back={key} />}
      <DetailsKey
        ref={key}
        open={open}
        controls={foldId}
        onToggle={() => {
          setOpen(!open);
          if (!open) keepCardInView(key.current);
        }}
      >
        {label}
      </DetailsKey>
      <div id={foldId} hidden={!open} className="mt-2 flex flex-col gap-1 text-body">
        {children}
      </div>
    </div>
  );
}

/** Brings the card whose Details `key` just opened into view, keys clear; in a card group's open
 * letter, the letter's own card, not the whole group. */
export function keepCardInView(key: HTMLElement | null): void {
  if (!key) return;
  bringOpenedIntoView(() =>
    key.closest("[data-letter]")
      ? key.closest<HTMLElement>("[data-card]")
      : (key.closest<HTMLElement>("[data-need]") ?? key.closest<HTMLElement>("[data-card]")),
  );
}

/** Details open is one open thing: one Escape folds it, before the card it sits in, and focus goes
 * back to its key. */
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
