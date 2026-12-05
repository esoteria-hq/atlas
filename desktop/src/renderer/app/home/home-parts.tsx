// Pieces Home's sections share: a section with its label (and how many it holds), its quiet links
// at its end (and a printed say hint), and a row that is one thing (a mark, its words, its time) and
// opens it; a row for something Atlas did wears the done mark.
import { type ComponentProps, type ReactNode, use, useId, useRef } from "react";
import type { SeenCard } from "../../../contract/generated";
import { NOTHING_SEEN, useCardSeen } from "../../api/card-seen";
import { WithoutLight, WORK_LIT } from "../../components/lit-card";
import { ListItem, listKey } from "../../components/long-list";
import { OpenLayer } from "../../components/open-layer";
import { Icon, type IconName } from "../../components/icon";
import { SectionLabel } from "../../components/page";
import { ROVING_ROW } from "../../components/use-roving-list";
import { nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";

/** A section's link: its words and where it goes. */
interface SectionLink {
  label: string;
  go: () => void;
}

export function HomeSection({
  label,
  count,
  links = [],
  more,
  hint,
  anchor,
  tone,
  children,
}: {
  label: string;
  /** How many things the section holds, beside its label. */
  count?: number;
  /** "stopped": the label says Atlas is stopped, in ink behind the pause mark (R70). */
  tone?: "stopped";
  /** Quiet links before `more`. */
  links?: readonly SectionLink[];
  /** The section's last link, with its arrow. */
  more?: SectionLink;
  /** A printed say hint at the label line's right end, before the links. */
  hint?: ReactNode;
  /** Its row in the app map (`atlas/ui_map.json`), which a link in Atlas's answer opens at. */
  anchor?: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      data-ui-anchor={anchor}
      className="@container flex flex-col gap-3"
    >
      <div className="flex items-baseline gap-3">
        <SectionLabel id={id} count={count} tone={tone}>
          {label}
        </SectionLabel>
        {(links.length > 0 || more || hint) && (
          <span className="ml-auto flex items-baseline gap-4">
            {hint}
            {links.map((link) => (
              <button key={link.label} type="button" onClick={link.go} className={LINK}>
                {link.label}
              </button>
            ))}
            {more && (
              <button type="button" onClick={more.go} className={LINK}>
                {more.label}
                <Icon name="right" size="xs" />
              </button>
            )}
          </span>
        )}
      </div>
      {children}
    </section>
  );
}

const LINK = "inline-flex items-center gap-1 text-meta text-ink-3 transition-colors hover:text-ink";

/** A list of rows flat on the page (REDESIGN-R5 P2): no sheet around them, a hairline between
 * rows from the text column. */
export function HomeRows({ children }: { children: ReactNode }) {
  return <ul className="m-0 flex list-none flex-col p-0">{children}</ul>;
}

/** R143 (R136 extended, one grammar): a row for something Atlas did that the user has not seen is
 * named by its printed title, then `, new`, as one written to be read is `, unread` (`unreadName`);
 * a seen one by its title alone. */
export const newName = (title: string, unseen: boolean): string =>
  unseen ? `${title}, new` : title;

/** A row's button: flat at rest, tinted under the pointer, raised as the keyboard's place (the
 * window's ink focus ring stays on it). Raised, its own hairline and the next row's step aside. */
const ROW_BUTTON = cn(
  "group flex w-full items-center gap-3 rounded-[10px] px-3 text-left transition-[color,background-color,transform] duration-150 ease-paper hover:bg-paper/70",
  // Pressed: 0.98 for the tap's 120 ms, none under reduced motion (R26).
  "active:scale-[0.98] active:duration-[var(--dur-tap)] motion-reduce:active:scale-100",
  "[:root[data-keyboard]_&:focus-visible]:relative [:root[data-keyboard]_&:focus-visible]:z-[1] [:root[data-keyboard]_&:focus-visible]:bg-paper-2 [:root[data-keyboard]_&:focus-visible]:[box-shadow:var(--shadow-raise)]",
  "[:root[data-keyboard]_&:focus-visible>div]:border-transparent",
);

/** A row's time: drawn only while the row is under the pointer or is the keyboard's place, with
 * no change of layout (REDESIGN-R5 15.16); the row's description keeps it. */
export const ROW_TIME =
  "tabular-nums opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100";

/** A row's `li`: no line above the row after a raised one. */
const ROW_ITEM = "[&:has(:focus-visible)+li_div]:border-transparent";

/** A row opened in place with its body under it (R46): one raised surface with 20 px clear above
 * and below, the row's own tint, raise and hairlines not drawn (the raise is the surface). The
 * surface is its own layer (`OPEN_SURFACE`) over the dot light and under the row and its body, so
 * the light shows only around it, as a card's does. */
const OPEN_ITEM = cn(
  "relative my-5 rounded-[14px] [&+li_div]:border-transparent",
  "[&>button]:relative [&>button]:z-[1] [&>button]:bg-transparent! [&>button]:shadow-none! [&>button>div]:border-transparent",
);
const OPEN_SURFACE = "raise pointer-events-none absolute! inset-0 z-0! rounded-[14px]";

/** The hairline above a row, drawn from the text column (the mark sits outside it); none above
 * the first row. */
const INSET_LINE =
  "flex min-w-0 flex-1 items-center gap-3 self-stretch border-t border-hair-2 [li:first-child_&]:border-t-0";

/** The list's last row when Home shows only the first few: how many more there are, so none is
 * out of sight without a word, and where they all are. A fold row (R99). */
export function HomeMore({
  words,
  figure,
  onOpen,
}: {
  words: string;
  /** A money figure at the row's right end, before the arrow (T1 "d", R60). */
  figure?: string | null;
  onOpen: () => void;
}) {
  return <FoldRow words={words} figure={figure} onOpen={onOpen} />;
}

/** The first row in `scope` that was not there before a fold opened. */
function revealed(scope: Element, before: ReadonlySet<Element>): HTMLElement | undefined {
  return [...scope.querySelectorAll<HTMLElement>("[data-roving]")].find(
    (row) => !before.has(row) && !row.closest("[hidden], [inert]"),
  );
}

/** R99: the one fold row, wherever a list folds or leads on (`5 more today`, `Behind the scenes`,
 * `Show earlier`, `This week`, `How long documents stay`, `Everything Atlas knows`, a person
 * list's `2 more`, Action updates' `196 more`): a one-line row, 44 px, `text-meta`, its arrow when
 * it goes elsewhere or its chevron when it opens in place (`expanded` given, or `mark`), raised as
 * the keyboard's place, the inset hairline above it as above any row. `indent` keeps the list's
 * mark column. */
export function FoldRow({
  words,
  figure,
  onOpen,
  expanded,
  controls,
  indent = true,
  label,
  description,
  disabled = false,
  mark,
}: {
  words: ReactNode;
  figure?: string | null;
  onOpen: () => void;
  /** Set on a fold that opens in place: whether it is open now. */
  expanded?: boolean;
  /** The id of what it opens in place. */
  controls?: string;
  /** Keep the mark column's room before the words (rows with marks above it). */
  indent?: boolean;
  /** Its accessible name, when the words are not it. */
  label?: string;
  /** What it holds, said and shown on hover, not drawn. */
  description?: string;
  disabled?: boolean;
  /** Its mark: the arrow (goes elsewhere), the chevron (opens in place), or down (reads more in
   * place). By default the chevron when `expanded` is given, else the arrow. */
  mark?: "arrow" | "chevron" | "down";
}) {
  const described = useId();
  const shownMark = mark ?? (expanded !== undefined ? "chevron" : "arrow");
  return (
    <li className={cn(ROW_ITEM, !indent && "-mx-3")} data-fold-row="">
      <button
        data-raw="row"
        type="button"
        {...ROVING_ROW}
        aria-expanded={expanded}
        aria-controls={controls}
        aria-label={label}
        aria-describedby={description ? described : undefined}
        title={description}
        disabled={disabled}
        onClick={(event) => {
          // Pressed by key (a click's detail is 0), the keyboard goes to the first row it revealed,
          // since the fold row itself may go (Rule C.7).
          const scope = event.currentTarget.closest("main") ?? document.body;
          const before =
            event.detail === 0 ? new Set(scope.querySelectorAll("[data-roving]")) : null;
          onOpen();
          if (before) nextFrame(() => nextFrame(() => revealed(scope, before)?.focus()));
        }}
        className={cn(
          ROW_BUTTON,
          "text-meta text-ink-2 enabled:hover:text-ink disabled:text-ink-3",
        )}
      >
        {indent && <span aria-hidden="true" className="size-6 flex-none" />}
        <div className={cn(INSET_LINE, "min-h-11 justify-between py-2")}>
          <span className="flex min-w-0 items-center gap-1">
            {words}
            {shownMark !== "arrow" && (
              <Icon
                name={shownMark === "down" || expanded ? "down" : "chev"}
                size="xs"
                className="flex-none"
              />
            )}
          </span>
          {shownMark === "arrow" && (
            <span className="flex items-baseline gap-3">
              {figure && <span className="font-medium text-ink tabular-nums">{figure}</span>}
              <span aria-hidden="true">→</span>
            </span>
          )}
        </div>
      </button>
      {description && (
        <span id={described} hidden>
          {description}
        </span>
      )}
    </li>
  );
}

export function HomeRow({
  icon,
  done = false,
  lead,
  title,
  line,
  end,
  onOpen,
  label,
  description,
  expanded,
  unread = false,
  data,
  body,
  lit = false,
  card,
  onClose,
  after,
  afterRoom = "pr-[90px]",
  className,
  item,
  listKey: key,
  seen = NOTHING_SEEN,
}: {
  icon?: IconName;
  /** Something Atlas did: its mark is What Atlas did's (R105); "out" when it reached someone in
   * the user's name (the ink disc). */
  done?: boolean | "out";
  /** What stands where the icon would (a meeting's time). */
  lead?: ReactNode;
  title: ReactNode;
  line?: ReactNode;
  end?: ReactNode;
  onOpen: () => void;
  label: string;
  /** What a screen reader says after the label: what the marks and the end column show; a
   * plain-words line when none is given. */
  description?: string;
  /** Set on a row that opens in place: whether it is open now. */
  expanded?: boolean;
  /** Unread or new: the row sits on the resting card at rest (R134), its hairlines step aside. */
  unread?: boolean;
  /** `data-*` attributes for the row's button (a need's key, for focus to find it). */
  data?: Record<`data-${string}`, string>;
  /** The row opened in place: its body, drawn under the row inside the same raised surface. */
  body?: ReactNode;
  /** The open row holds the light (R46): the surface wears the dot light and is the current one. */
  lit?: boolean;
  /** The open row's key, as a card's `data-card`. */
  card?: string;
  /** Escape anywhere in the open row closes it; focus returns to the row. */
  onClose?: () => void;
  /** Keys of the row's own at its right end, outside the row's button (a switch, a menu): each
   * takes Tab; the row keeps room for them under its raise (R49). */
  after?: ReactNode;
  /** The room the row keeps for `after` (a switch and a menu key by default). */
  afterRoom?: string;
  className?: string;
  /** More for the row's `li` (a drop box's drag events). */
  item?: Omit<ComponentProps<"li">, "className" | "children">;
  /** The row's key in its list, by which coming back to the page finds it (Rule C.6); main's
   * `listKey` prop of the same name. */
  listKey?: string;
  /** The cards the row, and its body once open, put on screen: reported seen once they stay in
   * view (`useCardSeen`); none for a row that is no card. */
  seen?: readonly SeenCard[];
}) {
  const described = useId();
  const row = useRef<HTMLButtonElement>(null);
  useCardSeen(row, seen);
  const said = description || (typeof line === "string" ? line : undefined);
  const open = body !== undefined && body !== null && body !== false;
  const plain = use(WithoutLight);
  // No icon and nothing in its place: no mark column, the title on the column's left edge and the
  // row's tint hanging 12 px outside it (R49: rows of one kind carry no repeated mark).
  const marked = !!icon || lead !== undefined;
  return (
    // In a long list (`components/long-list.tsx`) the row says where it stands in the whole list
    // (`ListItem`); in a short one it is a plain item.
    <ListItem
      {...item}
      {...(key ? listKey(key) : {})}
      className={cn(
        ROW_ITEM,
        !marked && "-mx-3",
        after !== undefined && "relative",
        className,
        unread && "[&+li_div]:border-transparent",
        open && OPEN_ITEM,
        open && lit && !plain && "dotlight",
      )}
      {...(open && lit && plain && WORK_LIT)}
      data-card={open ? card : undefined}
      aria-current={open && lit ? "true" : undefined}
    >
      <button
        data-raw="row"
        ref={row}
        type="button"
        {...ROVING_ROW}
        {...data}
        aria-label={label}
        aria-describedby={said ? described : undefined}
        aria-expanded={expanded}
        onClick={onOpen}
        className={cn(
          ROW_BUTTON,
          // Unread at rest: the resting card, never the raise, which is the keyboard's place
          // (R134); focus steps it up to the raise and the outline as any row.
          unread && "unread-rest [&>div]:border-transparent",
          // Its head row inside the light: the light is its focus mark (Rule A.4), except under
          // forced colours or more contrast, where the light may not show (bar 8.2).
          open &&
            lit &&
            !plain &&
            "focus-visible:outline-none contrast-more:focus-visible:outline-2 contrast-more:focus-visible:outline-solid forced-colors:focus-visible:outline-2 forced-colors:focus-visible:outline-solid",
        )}
      >
        {lead ??
          (!marked ? null : done ? (
            // R105: one act, one mark: What Atlas did's (an ink disc for what reached someone in
            // the user's name, else paper with a hairline), never a colour of its own.
            <span
              role="img"
              aria-label="Done"
              className={cn(
                "grid size-6 flex-none place-items-center rounded-full",
                done === "out"
                  ? "bg-ink text-paper-2"
                  : "bg-paper text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]",
              )}
            >
              {icon && <Icon name={icon} size="s" />}
            </span>
          ) : (
            <span className="grid size-6 flex-none place-items-center text-ink-2">
              {icon && <Icon name={icon} size="s" />}
            </span>
          ))}
        <div
          className={cn(
            INSET_LINE,
            "min-h-11",
            line ? "py-2" : "py-2.5",
            // Room for the keys after the button, so the raise and the hairline run under them.
            after !== undefined && afterRoom,
          )}
        >
          <span className="flex min-w-0 flex-1 flex-col">
            <span className="fade-end leading-5 font-medium text-ink">{title}</span>
            {line && <span className="truncate text-meta leading-[18px] text-ink-3">{line}</span>}
          </span>
          {end && (
            <span className="flex flex-none items-center gap-2 text-meta text-ink-3">{end}</span>
          )}
        </div>
      </button>
      {said && (
        <span id={described} hidden>
          {said}
        </span>
      )}
      {after !== undefined && (
        <span className="absolute inset-y-0 right-3 z-[2] flex items-center gap-2">{after}</span>
      )}
      {open && (
        <>
          <span aria-hidden="true" data-open-surface="" className={OPEN_SURFACE} />
          {/* Open, it is one layer: Escape closes it from anywhere, focus back on the row (Rule
              B). The layer is its body, so the row itself never remounts as it opens. */}
          {onClose ? (
            <OpenLayer
              onClose={() => {
                onClose();
                row.current?.focus();
              }}
            >
              <div className="relative z-[1]">{body}</div>
            </OpenLayer>
          ) : (
            <div className="relative z-[1]">{body}</div>
          )}
        </>
      )}
    </ListItem>
  );
}
