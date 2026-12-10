// Pieces Home's sections share: a section with its label (and how many it holds), its quiet links
// at its end (and a printed say hint), and a row that is one thing (a mark, its words, its time) and
// opens it; a row for something Atlas did wears the done mark.
import { type ComponentProps, type ReactNode, use, useId, useRef } from "react";
import type { SeenCard } from "../../../contract/generated";
import { NOTHING_SEEN, useCardSeen } from "../../api/card-seen";
import { WithoutLight, WORK_LIT } from "../../components/lit-card";
import { ListItem, listKey } from "../../components/long-list";
import { OpenLayer } from "../../components/open-layer";
import { shouldCollapseOnClick } from "../../components/card-frame";
import { FoldRow, INSET_LINE, ROW_BUTTON, ROW_ITEM, ROW_TIME } from "../../components/fold-row";
import { Icon, type IconName } from "../../components/icon";
import { SectionLabel } from "../../components/page";
import { ROVING_ROW } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";

export { FoldRow, ROW_TIME };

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
  count?: number | undefined;
  tone?: "stopped" | undefined;
  links?: readonly SectionLink[];
  more?: SectionLink | undefined;
  hint?: ReactNode;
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
        <SectionLabel
          id={id}
          {...(count !== undefined ? { count } : {})}
          {...(tone !== undefined ? { tone } : {})}
        >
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

export function HomeRows({ children }: { children: ReactNode }) {
  return <ul className="m-0 flex list-none flex-col p-0">{children}</ul>;
}

export const newName = (title: string, unseen: boolean): string =>
  unseen ? `${title}, new` : title;

const OPEN_ITEM = cn(
  "relative my-5 rounded-[14px] [&+li>button>div]:border-transparent",
  "[&>button]:relative [&>button]:z-[1] [&>button]:bg-transparent! [&>button]:shadow-none! [&>button>div]:border-transparent",
);
const OPEN_SURFACE =
  "raise pointer-events-none absolute! inset-0 z-0! rounded-[14px] border border-hair-2";

export function HomeMore({
  words,
  figure,
  onOpen,
}: {
  words: string;
  figure?: string | null;
  onOpen: () => void;
}) {
  return <FoldRow words={words} figure={figure ?? null} onOpen={onOpen} />;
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
  hoverActions,
  className,
  item,
  listKey: key,
  seen = NOTHING_SEEN,
}: {
  icon?: IconName;
  done?: boolean | "out";
  lead?: ReactNode;
  title: ReactNode;
  line?: ReactNode;
  end?: ReactNode;
  onOpen: () => void;
  label: string;
  description?: string;
  expanded?: boolean;
  unread?: boolean;
  data?: Record<`data-${string}`, string>;
  body?: ReactNode;
  lit?: boolean;
  card?: string;
  onClose?: () => void;
  after?: ReactNode;
  afterRoom?: string;
  hoverActions?: ReactNode;
  className?: string;
  item?: Omit<ComponentProps<"li">, "className" | "children">;
  listKey?: string;
  seen?: readonly SeenCard[];
}) {
  const described = useId();
  const row = useRef<HTMLButtonElement>(null);
  const editingAtPress = useRef(false);
  useCardSeen(row, seen);
  const said = description || (typeof line === "string" ? line : undefined);
  const open = body !== undefined && body !== null && body !== false;
  const plain = use(WithoutLight);
  // No icon and nothing in its place: no mark column, the title on the column's left edge and the
  // row's tint hanging 12 px outside it (rows of one kind carry no repeated mark).
  const marked = !!icon || lead !== undefined;
  return (
    <ListItem
      {...item}
      {...(key ? listKey(key) : {})}
      className={cn(
        ROW_ITEM,
        !marked && "-mx-3",
        (after !== undefined || hoverActions !== undefined) && "group/row relative",
        className,
        unread && "[&+li>button>div]:border-transparent",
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
          open && "px-4 pt-1",
          unread && "unread-rest [&>div]:border-transparent",
        )}
      >
        {lead ??
          (!marked ? null : done ? (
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
            after !== undefined && afterRoom,
          )}
        >
          <span className="flex min-w-0 flex-1 flex-col">
            <span className="truncate leading-5 font-medium text-ink">{title}</span>
            {line && <span className="truncate text-meta leading-[18px] text-ink-3">{line}</span>}
          </span>
          {end && (
            <span
              className={cn(
                "flex flex-none items-center gap-2 text-meta text-ink-3",
                hoverActions !== undefined && "transition-opacity group-hover/row:opacity-0",
              )}
            >
              {end}
            </span>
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
      {hoverActions !== undefined && !open && (
        <span className="pointer-events-none absolute inset-y-0 right-2 z-[2] flex items-center gap-1 rounded-full bg-paper pl-3 opacity-0 transition-opacity group-hover/row:pointer-events-auto group-hover/row:opacity-100">
          {hoverActions}
        </span>
      )}
      {open && (
        <>
          <span aria-hidden="true" data-open-surface="" className={OPEN_SURFACE} />
          {onClose ? (
            <OpenLayer
              onClose={() => {
                onClose();
                row.current?.focus();
              }}
            >
              <div
                className="relative z-[1] cursor-pointer"
                onPointerDownCapture={(event) => {
                  editingAtPress.current = !!event.currentTarget.querySelector(
                    "input, textarea, select, [contenteditable='true']",
                  );
                }}
                onClick={(event) => {
                  const wasEditing = editingAtPress.current;
                  editingAtPress.current = false;
                  if (!wasEditing && shouldCollapseOnClick(event, event.currentTarget)) onClose();
                }}
              >
                {body}
              </div>
            </OpenLayer>
          ) : (
            <div className="relative z-[1]">{body}</div>
          )}
        </>
      )}
    </ListItem>
  );
}
