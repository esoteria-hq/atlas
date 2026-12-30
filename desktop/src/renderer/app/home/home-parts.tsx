// Pieces Home's sections share: a section with its label (and how many it holds), its quiet links
// at its end (and a printed say hint), and a row that is one thing (a mark, its words, its time)
// and opens it; a row for something Atlas did wears the done mark.
import { type ComponentProps, type ReactNode, type RefObject, use, useId, useRef } from "react";
import type { SeenCard } from "../../../contract/generated";
import { NOTHING_SEEN, useCardSeen } from "../../api/card-seen";
import { ListItem, listKey } from "../../components/long-list";
import { FoldRow, INSET_LINE, ROW_BUTTON, ROW_ITEM, ROW_TIME } from "../../components/fold-row";
import { Icon, type IconName } from "../../components/icon";
import { SectionLabel } from "../../components/page";
import { ROVING_ROW } from "../../components/use-roving-list";
import type { Light } from "../../lib/lights";
import { cn } from "../../lib/utils";
import { HomeLeaf, InRow, LeafAdds, LeafGroup, type LeafTime } from "./home-leaf";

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
  const name = (
    <SectionLabel
      id={id}
      {...(count !== undefined ? { count } : {})}
      {...(tone !== undefined ? { tone } : {})}
    >
      {label}
    </SectionLabel>
  );
  const goes = more && (
    <button type="button" onClick={more.go} className={LINK}>
      {more.label}
      <Icon name="right" size="xs" />
    </button>
  );
  if (use(InRow))
    return (
      <LeafGroup
        id={id}
        name={name}
        said={label}
        anchor={anchor}
        foot={
          (hint || goes) && (
            <>
              {hint}
              {goes}
            </>
          )
        }
      >
        {children}
      </LeafGroup>
    );
  return (
    <section
      aria-labelledby={id}
      data-ui-anchor={anchor}
      className="@container flex flex-col gap-3"
    >
      <div className="flex items-center gap-3">
        {name}
        {(links.length > 0 || more || hint) && (
          <span className="ml-auto flex items-center gap-4">
            {hint}
            {links.map((link) => (
              <button key={link.label} type="button" onClick={link.go} className={LINK}>
                {link.label}
              </button>
            ))}
            {goes}
          </span>
        )}
      </div>
      {children}
    </section>
  );
}

const LINK = "inline-flex items-center gap-1 text-meta text-ink-3 transition-colors hover:text-ink";

export function HomeRows({ children }: { children: ReactNode }) {
  const inRow = use(InRow);
  return <ul className={inRow ? "home-leaves" : "m-0 flex list-none flex-col p-0"}>{children}</ul>;
}

export const newName = (title: string, unseen: boolean): string =>
  unseen ? `${title}, new` : title;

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

/** A row's own icon stands bare on the column's left edge, under the section's title. */
const ROW_ICON = "grid h-8 w-[18px] flex-none place-items-center";

interface RowProps {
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
  after?: ReactNode;
  afterRoom?: string;
  hoverActions?: ReactNode;
  className?: string;
  item?: Omit<ComponentProps<"li">, "className" | "children">;
  listKey?: string;
  seen?: readonly SeenCard[];
}

/** What a row has only as a leaf in Home's own row. */
interface LeafProps {
  /** The fact shown under the hand; without one, the row's line. */
  fact?: ReactNode;
  /** Its hour, at the leaf's foot. */
  when?: ReactNode;
  time?: LeafTime;
  light?: Light;
  /** The card it opens to, over the row. */
  body?: ReactNode;
  lit?: boolean;
  card?: string;
  onClose?: () => void;
}

/** One thing and a way to it: a leaf in Home's row, a line in any other list. */
export function HomeRow(props: RowProps & LeafProps) {
  const row = useRef<HTMLButtonElement>(null);
  useCardSeen(row, props.seen ?? NOTHING_SEEN);
  return use(InRow) ? <RowLeaf {...props} row={row} /> : <RowLine {...props} row={row} />;
}

type Drawn = { row: RefObject<HTMLButtonElement | null> };

function RowLeaf({
  line,
  fact,
  description,
  listKey: itemKey,
  hoverActions,
  onClose,
  data,
  row,
  ...rest
}: RowProps & LeafProps & Drawn) {
  const added = use(LeafAdds);
  const adds = (itemKey && added?.(itemKey)) || null;
  return (
    <HomeLeaf
      {...rest}
      lead={rest.icon ? adds?.lead : rest.lead}
      fact={fact ?? line ?? adds?.fact}
      said={description || (typeof line === "string" ? line : undefined)}
      waits={data?.["data-need-row"] !== undefined}
      data={data}
      keys={hoverActions ?? adds?.keys}
      itemKey={itemKey}
      button={row}
      onClose={
        onClose &&
        (() => {
          onClose();
          row.current?.focus({ preventScroll: true });
        })
      }
    />
  );
}

function RowLine({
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
  after,
  afterRoom = "pr-[90px]",
  hoverActions,
  className,
  item,
  listKey: key,
  row,
}: RowProps & Drawn) {
  const described = useId();
  const said = description || (typeof line === "string" ? line : undefined);
  // A bare icon, or the title where rows of one kind carry none, stands on the column's left edge,
  // and the row's tint hangs 12 px outside it.
  const marked = !!icon || lead !== undefined;
  return (
    <ListItem
      {...item}
      {...(key ? listKey(key) : {})}
      className={cn(
        ROW_ITEM,
        lead === undefined && "-mx-3",
        (after !== undefined || hoverActions !== undefined) && "group/row relative",
        className,
        unread && "[&+li>button>div]:border-transparent",
      )}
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
        className={cn(ROW_BUTTON, unread && "unread-rest [&>div]:border-transparent")}
      >
        {lead ??
          (!marked ? null : done ? (
            <span
              role="img"
              aria-label="Done"
              className={cn(ROW_ICON, done === "out" ? "text-ink" : "text-ink-3")}
            >
              {icon && <Icon name={icon} />}
            </span>
          ) : (
            icon && (
              <span aria-hidden="true" className={cn(ROW_ICON, "text-ink-2")}>
                <Icon name={icon} />
              </span>
            )
          ))}
        <div
          className={cn(
            INSET_LINE,
            "min-h-12",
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
      {hoverActions !== undefined && (
        <span className="pointer-events-none absolute inset-y-0 right-2 z-[2] flex items-center gap-1 rounded-[6px] bg-paper pl-3 opacity-0 transition-opacity group-hover/row:pointer-events-auto group-hover/row:opacity-100">
          {hoverActions}
        </span>
      )}
    </ListItem>
  );
}
