// One thing in a list of what Atlas made: the Library's list, and the Documents page, which is that
// list for what Atlas wrote. Its kind's icon, filled while it is unread; its name and its one line;
// what it came from and when at the end. Its own keys show under the pointer.
import type { ReactNode } from "react";
import { INSET_LINE, ROW_BUTTON, ROW_ITEM } from "../../components/fold-row";
import { Icon, type IconName } from "../../components/icon";
import { lightOfIcon } from "../../components/icon-light";
import { ListItem, listKey } from "../../components/long-list";
import { type Letters, lettered } from "../make";
import { ROVING_ROW } from "../../components/use-roving-list";
import type { Light } from "../../lib/lights";
import { cn } from "../../lib/utils";

export function ShelfRow({
  id,
  icon,
  light,
  title,
  line,
  from,
  when,
  unread = false,
  label,
  description,
  onOpen,
  lead,
  keys,
  selected = false,
  data,
  letters,
}: {
  id: string;
  icon: IconName;
  /** Its kind's ink, where that isn't its icon's. */
  light?: Light | undefined;
  title: string;
  line?: string | null | undefined;
  /** Where it came from, or its kind. */
  from?: string | null | undefined;
  when: string;
  unread?: boolean;
  label: string;
  description?: string | undefined;
  onOpen: () => void;
  /** Drawn over its icon: the key that selects it. */
  lead?: ReactNode;
  /** At its end, over its time. */
  keys?: ReactNode;
  selected?: boolean;
  data?: Readonly<Record<`data-${string}`, string>> | undefined;
  /** What a letter does while the keyboard is on it. */
  letters?: Letters | undefined;
}) {
  return (
    <ListItem {...listKey(id)} {...data} className={cn(ROW_ITEM, "group/row relative")}>
      <button
        type="button"
        data-raw="row"
        {...ROVING_ROW}
        aria-label={label}
        aria-description={description}
        {...lettered(letters)}
        onClick={onOpen}
        className={cn(ROW_BUTTON, selected && "bg-paper")}
      >
        <span
          data-light={light ?? lightOfIcon(icon)}
          className={cn(
            "kind-ink flex flex-none",
            lead !== undefined && "transition-opacity duration-150 group-hover/row:opacity-0",
            lead !== undefined && selected && "opacity-0",
          )}
        >
          <Icon name={icon} solid={unread} />
        </span>
        <span className={cn(INSET_LINE, "min-h-12 py-2")}>
          <span className="flex min-w-0 flex-1 flex-col">
            <span
              className={cn(
                "truncate leading-5",
                unread ? "font-medium text-ink" : "font-normal text-ink",
              )}
            >
              {title}
            </span>
            {line && <span className="truncate text-meta leading-[18px] text-ink-3">{line}</span>}
          </span>
          <span
            className={cn(
              "flex flex-none items-center gap-5 text-meta text-ink-3",
              keys !== undefined && "transition-opacity duration-150 group-hover/row:opacity-0",
            )}
          >
            {from && (
              <span title={from} className="max-w-[200px] truncate max-[760px]:hidden">
                {from}
              </span>
            )}
            {when && <span className="min-w-[72px] text-right whitespace-nowrap">{when}</span>}
          </span>
        </span>
      </button>
      {lead}
      {keys}
    </ListItem>
  );
}
