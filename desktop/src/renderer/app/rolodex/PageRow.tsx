// One page in the Rolodex's list: initials, name and subtitle, plus quiet deal and follow-up cues.
import type { RolodexPageEntry } from "../../api/rolodex-pages";
import { ROVING_ROW } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { fmtAmount, initials } from "./people-words";
import { daysGoneQuiet, isCold } from "./rolodex-tabs";
import { rowLine } from "./rolodex-words";

export function PageRow({
  entry,
  now,
  zone,
  onOpen,
}: {
  entry: RolodexPageEntry;
  now: number;
  zone: string | undefined;
  onOpen: () => void;
}) {
  const line = rowLine(entry);
  const deal =
    entry.kind === "person" && entry.open_deal?.amount != null
      ? fmtAmount(entry.open_deal.amount, entry.open_deal.currency)
      : null;
  const quietDays = isCold(entry, now, zone) ? daysGoneQuiet(entry.last_touch, now, zone) : null;
  const hasMeta =
    deal !== null || entry.user_owes > 0 || entry.waiting_on_user || quietDays !== null;

  return (
    <button
      data-raw="row"
      type="button"
      onClick={onOpen}
      {...ROVING_ROW}
      data-roving-words={entry.name}
      className={cn(
        "relative flex w-full items-center gap-3 rounded-[10px] px-4 py-2 text-left",
        "before:pointer-events-none before:absolute before:top-0 before:right-4 before:left-[60px] before:border-t before:border-hair-2 first:before:hidden",
        "transition-colors duration-150 [content-visibility:auto] [contain-intrinsic-size:auto_56px] [@media(hover:hover)]:hover:bg-paper/70",
        // Raised above its neighbours: the row's paint containment would clip its shadow.
        "[:root[data-keyboard]_&:focus-visible]:z-[1] [:root[data-keyboard]_&:focus-visible]:bg-paper-2 [:root[data-keyboard]_&:focus-visible]:[box-shadow:var(--shadow-raise)] [:root[data-keyboard]_&:focus-visible]:[content-visibility:visible] [:root[data-keyboard]_&:focus-visible]:before:hidden",
        "[:root[data-keyboard]_&:focus-visible+button]:before:hidden",
      )}
    >
      <span
        aria-hidden="true"
        className="grid size-8 flex-none place-items-center rounded-full bg-paper text-[11px] font-medium text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
      >
        {initials(entry.name)}
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <b className="truncate text-row font-medium text-ink [unicode-bidi:plaintext]">
          {entry.name}
        </b>
        {line && <span className="truncate text-meta leading-[18px] text-ink-3">{line}</span>}
      </span>
      {hasMeta && (
        <span className="flex flex-wrap items-center justify-end gap-2">
          {deal !== null && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-grow-soft px-2 py-0.5 text-faint font-medium whitespace-nowrap text-ink tabular-nums shadow-[inset_0_0_0_1px_var(--color-grow-line)]">
              <span aria-hidden="true" className="size-[7px] flex-none rounded-full bg-grow" />
              {deal}
            </span>
          )}
          {entry.user_owes > 0 ? (
            <span className="rounded-full bg-paper px-2.5 py-0.5 text-faint whitespace-nowrap text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
              <span className="text-ink-3">You owe</span>{" "}
              <span className="font-medium text-ink tabular-nums">{entry.user_owes}</span>
            </span>
          ) : entry.waiting_on_user ? (
            <span className="text-faint whitespace-nowrap text-ink-3">Waiting on you</span>
          ) : null}
          {quietDays !== null && (
            <span className="text-faint whitespace-nowrap text-ink-3">
              Quiet <span className="font-medium text-ink tabular-nums">{quietDays}d</span>
            </span>
          )}
        </span>
      )}
    </button>
  );
}
