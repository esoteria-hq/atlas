// The installer's checklist, as setting Atlas up on this computer and updating it both show it.
import { Icon } from "../../components/icon";
import { Orb } from "../../components/orb/Orb";
import { computerWord } from "../../lib/platform";
import { cn } from "../../lib/utils";
import { type RowState, setUpRows } from "./set-up-words";

export function SetUpChecklist({
  label,
  states,
  note,
}: {
  label: string;
  states: RowState[];
  note?: string | undefined;
}) {
  return (
    <ol
      aria-label={label}
      className="m-0 flex w-full max-w-[420px] list-none flex-col rounded-paper-2 bg-paper-2 p-0 text-left shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      {setUpRows(computerWord()).map((row, at) => (
        <li
          key={row}
          aria-current={states[at] === "now" ? "step" : undefined}
          className={cn(
            "flex items-center gap-3 border-b border-hair-2 px-[18px] py-3.5 text-meta last:border-b-0",
            states[at] === "done" && "text-ink",
            states[at] === "now" && "font-bold text-ink",
            states[at] === "later" && "text-ink-3",
          )}
        >
          <span aria-hidden="true" className="grid size-[18px] flex-none place-items-center">
            {states[at] === "done" && <Icon name="check" size="s" className="text-done" />}
            {states[at] === "now" && <Orb size={18} state="working" />}
            {states[at] === "later" && (
              <i className="block size-3 rounded-full shadow-[inset_0_0_0_1.5px_var(--color-hair)]" />
            )}
          </span>
          {row}
          {states[at] === "done" && <span className="sr-only">, done</span>}
          {states[at] === "now" && note && (
            <span className="ml-auto font-normal text-ink-3 tabular-nums">
              <span className="sr-only">, </span>
              {note}
            </span>
          )}
        </li>
      ))}
    </ol>
  );
}
