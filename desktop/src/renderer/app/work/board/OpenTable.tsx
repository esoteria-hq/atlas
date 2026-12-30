// Operations' `Still open` (spec story 24): Atlas's open items as a table, the Deals table's sheet.
// Each row says what is open and when Atlas looks at it again, whose move it waits on
// (in words, the user's with its amber dot), how long it has been open, and when it is due.
// Each row is one `button`, a stop of the page's roving grid, and opens the chat whose work started
// the item; the head is for the eye, since each row's label and description say every column.
import type { OpenItemView } from "../../../../contract/generated";
import { Face } from "../../../components/face";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { dayKeyOf, dayLabelOf, daysFrom, inSentence } from "../../../lib/time";
import { cn } from "../../../lib/utils";
import { initials } from "../../rolodex";
import { OPEN } from "./board-words";

const COLUMNS = "grid grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)_96px_112px] items-center gap-4 px-4";

export function OpenHead() {
  return (
    <div
      aria-hidden="true"
      className={cn(COLUMNS, "min-h-[38px] text-faint font-medium text-ink-3")}
    >
      <span>{OPEN.what}</span>
      <span>{OPEN.waitingOn}</span>
      <span>{OPEN.since}</span>
      <span className="text-right">{OPEN.due}</span>
    </div>
  );
}

/** Whose move the item waits on: the user, the first person it names, Atlas, or no one. */
function waitingOn(item: OpenItemView): string {
  if (item.whose_move === "user") return OPEN.you;
  if (item.whose_move === "atlas") return OPEN.atlas;
  if (item.whose_move === "none") return OPEN.nobody;
  return item.people[0] ?? OPEN.them;
}

/** A day beside today's: "Today", "Tomorrow", "Yesterday", else "Mon Sep 28". */
function dayWords(at: number, now: number): string {
  return daysFrom(at, now) === 0 ? OPEN.today : dayLabelOf(dayKeyOf(at), dayKeyOf(now));
}

/** When Atlas looks again, inside a sentence: a check already due is today's. */
function againWords(at: number, now: number): string {
  return OPEN.lookAgain(inSentence(daysFrom(at, now) <= 0 ? OPEN.today : dayWords(at, now)));
}

export function OpenLine({
  item,
  now,
  onOpen,
}: {
  item: OpenItemView;
  now: number;
  onOpen: () => void;
}) {
  const who = waitingOn(item);
  const open = -daysFrom(item.since * 1000, now);
  const since = open <= 0 ? OPEN.today : OPEN.days(open);
  const deadline = item.deadline === null ? null : item.deadline * 1000;
  const due =
    deadline === null
      ? null
      : daysFrom(deadline, now) < 0
        ? OPEN.wasDue(inSentence(dayWords(deadline, now)))
        : dayWords(deadline, now);
  const again = item.next_check === null ? null : againWords(item.next_check * 1000, now);
  return (
    <li className="border-t border-hair-2 first:border-t-0">
      <button
        type="button"
        data-raw="row"
        {...ROVING_ROW}
        aria-label={item.heading}
        aria-description={[
          `${OPEN.waitingOn} ${who}`,
          `${OPEN.since} ${since}`,
          due && `${OPEN.due} ${due}`,
          again,
        ]
          .filter(Boolean)
          .join(", ")}
        onClick={onOpen}
        className={cn(
          COLUMNS,
          "min-h-14 w-full py-2 text-left text-body text-ink-2 hover:bg-paper",
        )}
      >
        <span className="flex min-w-0 flex-col">
          <span className="truncate font-medium text-ink">{item.heading}</span>
          {again && <span className="truncate text-meta text-ink-3">{again}</span>}
        </span>
        <span className="flex min-w-0 items-center gap-2">
          {item.whose_move === "them" && item.people[0] && (
            <Face name={item.people[0]} initials={initials(item.people[0])} size="s" />
          )}
          <span
            data-whose={item.whose_move}
            className={cn(
              item.whose_move === "user"
                ? "move-chip"
                : "min-w-0 truncate text-meta whitespace-nowrap text-ink-2",
            )}
          >
            {who}
          </span>
        </span>
        <span className="font-medium text-ink tabular-nums">{since}</span>
        <span className="text-right text-meta text-ink-3">{due}</span>
      </button>
    </li>
  );
}
