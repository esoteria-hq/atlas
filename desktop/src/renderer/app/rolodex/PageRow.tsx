// One page in the Rolodex's list: initials, the name and under it their company (a deal's company,
// stage and amount; who is in a topic), flat on the page with a hairline from the name's left edge
// (REDESIGN-R5 P2), raised as the keyboard's place. What they owe, when they were last in touch and
// what they are to the user live on the page itself (PersonPage), not in the list.
import type { RolodexPageEntry } from "../../api/rolodex-pages";
import { ROVING_ROW } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { initials } from "./people-words";
import { rowLine } from "./rolodex-words";

// Its page is read only once opened: the engine has Atlas write a page's overview when it is read,
// so a read as the pointer passes would be a model call and a change for every row it crosses.
export function PageRow({ entry, onOpen }: { entry: RolodexPageEntry; onOpen: () => void }) {
  const line = rowLine(entry);
  return (
    <button
      data-raw="row"
      type="button"
      onClick={onOpen}
      {...ROVING_ROW}
      data-roving-words={entry.name}
      className={cn(
        "relative flex w-full items-center gap-3 rounded-[10px] px-4 py-2 text-left",
        // The hairline above a row starts at the name (16 inset, 32 mark, 12 gap); none above the
        // first, none beside the raised row.
        "before:pointer-events-none before:absolute before:top-0 before:right-4 before:left-[60px] before:border-t before:border-hair-2 first:before:hidden",
        "transition-colors duration-150 [content-visibility:auto] [contain-intrinsic-size:auto_56px] [@media(hover:hover)]:hover:bg-paper/70",
        // The keyboard's place: the one raise (its shadow is never clipped by the row's own paint
        // containment), and the next row's hairline steps aside.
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
        <b className="fade-end text-row font-medium text-ink [unicode-bidi:plaintext]">
          {entry.name}
        </b>
        {line && <span className="truncate text-meta leading-[18px] text-ink-3">{line}</span>}
      </span>
    </button>
  );
}
