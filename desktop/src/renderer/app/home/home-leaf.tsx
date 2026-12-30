// One thing in Home's row, as a leaf: its plate, its words and its hour. Under the
// hand it rises and says one fact more, with the keys that settle it; pressed, it opens over the
// row.
import {
  type ComponentProps,
  createContext,
  type ReactNode,
  type RefObject,
  useId,
  useState,
} from "react";
import { useStore } from "@nanostores/react";
import { useRepZone } from "../../api/settings";
import { CardCloses } from "../../components/card-frame";
import { lightOfIcon } from "../../components/icon-light";
import { Icon, type IconName } from "../../components/icon";
import { ListItem, listKey } from "../../components/long-list";
import { OpenLayer } from "../../components/open-layer";
import { Plate } from "../../components/plate";
import { ROVING_ROW } from "../../components/use-roving-list";
import type { Light } from "../../lib/lights";
import { cn } from "../../lib/utils";
import { $lifted, $touched, useOnClock } from "../../store/home-day";
import { CutWords } from "../../components/cut-words";
import { holdStack, noteStack } from "../../components/stack-hand";
import "./stack.css";

/** Whether rows stand side by side as leaves: Home's own row, not a page's list. */
export const InRow = createContext(false);

/** The fact and the keys of a leaf, by its key, where the list that draws it has none. */
export const LeafAdds = createContext<
  ((key: string) => { fact?: ReactNode; lead?: ReactNode; keys?: ReactNode } | null) | null
>(null);

/** When a thing was, or is, for the clock over the row to find it by. */
export interface LeafTime {
  readonly at: number;
  readonly ends?: number | undefined;
  /** What the clock calls it. */
  readonly title: string;
}

export function HomeLeaf({
  icon,
  lead,
  title,
  fact,
  when,
  end,
  time,
  light,
  waits = false,
  onOpen,
  label,
  said,
  expanded,
  data,
  body,
  lit,
  card,
  onClose,
  keys,
  item,
  itemKey,
  button,
}: {
  icon?: IconName | undefined;
  /** In place of the plate: who did it. */
  lead?: ReactNode;
  /** Words, or `CutWords` in a look of their own. */
  title: ReactNode;
  /** The one fact more, shown under the hand. */
  fact?: ReactNode;
  /** At its foot, at rest: its hour. */
  when?: ReactNode;
  end?: ReactNode;
  time?: LeafTime | undefined;
  /** Its ink, where it isn't its icon's: amber for the user's move. */
  light?: Light | undefined;
  /** It is the user's to settle. */
  waits?: boolean;
  onOpen: () => void;
  label: string;
  said?: string | undefined;
  expanded?: boolean | undefined;
  data?: Record<`data-${string}`, string> | undefined;
  body?: ReactNode;
  lit?: boolean;
  card?: string | undefined;
  onClose?: (() => void) | undefined;
  keys?: ReactNode;
  item?: Omit<ComponentProps<"li">, "className" | "children"> | undefined;
  itemKey?: string | undefined;
  button: RefObject<HTMLButtonElement | null>;
}) {
  const described = useId();
  const open = !!body;
  const ink = light ?? (icon && lightOfIcon(icon));
  useOnClock(itemKey, time, ink, useRepZone());
  // A leaf that comes under a still pointer, in the place of one just settled, stays as it is until
  // the pointer has left it: a second press can't settle it too.
  const fresh = (node: HTMLDivElement | null) => {
    if (node && node.dataset.met === undefined) {
      node.dataset.met = "";
      if (node.matches(":hover")) node.dataset.fresh = "";
    }
  };
  const lifted = useStore($lifted) === itemKey && !!itemKey;
  const touch = (on: boolean) => {
    if (!itemKey) return;
    if (on) $touched.set(itemKey);
    else if ($touched.get() === itemKey) $touched.set(null);
  };
  return (
    <ListItem
      {...item}
      {...(itemKey ? listKey(itemKey) : {})}
      data-card={open ? card : undefined}
      aria-current={open && lit ? "true" : undefined}
      className="home-seat"
    >
      <div
        ref={fresh}
        className="home-leaf leaf"
        data-light={ink}
        data-lifted={lifted ? "" : undefined}
        data-open={open ? "" : undefined}
        data-more={fact || keys ? "" : undefined}
        onPointerEnter={() => touch(true)}
        onPointerLeave={(event) => {
          delete event.currentTarget.dataset.fresh;
          touch(false);
        }}
        onFocus={() => touch(true)}
        onBlur={() => touch(false)}
      >
        <button
          data-raw="row"
          ref={button}
          type="button"
          {...ROVING_ROW}
          {...data}
          aria-label={label}
          aria-describedby={said ? described : undefined}
          aria-expanded={expanded}
          onClick={onOpen}
          className="home-leaf-key"
        >
          <span className="flex w-full items-start gap-3">
            {lead ?? (icon && <Plate icon={icon} light={ink} tone={waits ? "ink" : "paper"} />)}
            <span className="grid min-h-9 min-w-0 flex-1 items-center">
              <span className="text-body leading-5 font-medium text-ink">
                {typeof title === "string" ? <CutWords>{title}</CutWords> : title}
              </span>
            </span>
          </span>
          {fact && (
            <span className="home-leaf-more">
              <span className="block min-h-0 overflow-hidden">
                <span className="block pt-1.5 pb-2.5">
                  <span className="line-clamp-2 text-meta leading-[18px] text-ink-2">
                    {typeof fact === "string" ? <CutWords>{fact}</CutWords> : fact}
                  </span>
                </span>
              </span>
            </span>
          )}
          <span className="home-leaf-foot">
            <span className="min-w-0 truncate">{when}</span>
            {end && <span className="ml-auto flex flex-none items-center gap-2">{end}</span>}
          </span>
        </button>
        {said && (
          <span id={described} hidden>
            {said}
          </span>
        )}
        {keys && <div className="home-leaf-keys">{keys}</div>}
      </div>
      {open && onClose && (
        <HomeStage lit={lit ?? false} onClose={onClose}>
          {body}
        </HomeStage>
      )}
    </ListItem>
  );
}

/** What a leaf opens to, floating over the row in the middle of the page. */
function HomeStage({
  lit,
  onClose,
  children,
}: {
  /** What is said aloud is for it. */
  lit: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <OpenLayer onClose={onClose}>
      <div data-open-row="" className="home-stage">
        <InRow value={false}>
          <CardCloses value={onClose}>
            <div className={cn("rounded-paper-2", lit && "dotlight")}>{children}</div>
          </CardCloses>
        </InRow>
      </div>
    </OpenLayer>
  );
}

/** One stack in the row, its name over it. Where there is more than one leaf the name and the edges
 * under it are one key: it opens the stack, every leaf a row to read and press. */
export function LeafGroup({
  id,
  name,
  anchor,
  foot,
  more,
  said,
  children,
}: {
  id: string;
  name: ReactNode;
  /** The name as it is seen. */
  said: string;
  anchor?: string | undefined;
  /** On the first leaf's own foot: the words to say. */
  foot?: ReactNode;
  /** At the end of its name's line: the way to all of them. */
  more?: ReactNode;
  children: ReactNode;
}) {
  const [of, setOf] = useState(0);
  const [open, setOpen] = useState(false);
  return (
    <section
      ref={(node) => holdStack(node, open, { count: setOf, shut: () => setOpen(false) })}
      aria-labelledby={id}
      data-ui-anchor={anchor}
      data-stack-name={said}
      data-foot={foot || more ? "" : undefined}
      data-fan={open || undefined}
      className="home-group"
    >
      <div className="sr-only">{name}</div>
      {of > 1 ? (
        <button
          type="button"
          data-raw="word"
          aria-expanded={open}
          aria-label={open ? `Close ${said}` : `See all ${of} in ${said}`}
          // The focus stays where it is until the press is done: a leaf folding under the hand
          // would take the name out from under it.
          onMouseDown={(event) => event.preventDefault()}
          onClick={(event) => {
            // Pressed twice in a hurry it is open, not open and shut again.
            if (event.detail > 1) return;
            noteStack(event.currentTarget.parentElement);
            setOpen(!open);
          }}
          className="home-stack-name"
        >
          <b>
            {said}
            <span>{of}</span>
            <Icon name={open ? "down" : "chevu"} size="xs" />
          </b>
        </button>
      ) : (
        <span aria-hidden="true" className="home-stack-name">
          <b>{said}</b>
        </span>
      )}
      {children}
      {more && <div className="home-group-more">{more}</div>}
      {foot && <div className="home-group-foot">{foot}</div>}
    </section>
  );
}
