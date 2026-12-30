// The installer's checklist, as setting Atlas up on this computer and updating it both show it.
import { Icon, type IconName } from "../../components/icon";
import { Orb } from "../../components/orb/Orb";
import { computerWord } from "../../lib/platform";
import { cn } from "../../lib/utils";
import { type RowState, setUpRows } from "./set-up-words";

/** What each step brings: what Atlas runs on, Atlas, its start, and its place at startup. */
const STEP_ICONS: readonly IconName[] = ["layers", "download", "play", "computer"];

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
      className="m-0 flex w-full max-w-[420px] list-none flex-col p-0 text-left"
    >
      {setUpRows(computerWord()).map((row, at) => (
        <li
          key={row}
          aria-current={states[at] === "now" ? "step" : undefined}
          className={cn(
            "flex min-h-14 items-center gap-3.5 border-b border-hair-2 py-2.5 text-body last:border-b-0",
            states[at] === "done" && "text-ink",
            states[at] === "now" && "font-medium text-ink",
            states[at] === "later" && "text-ink-3",
          )}
        >
          <Icon
            name={STEP_ICONS[at] ?? "ops"}
            className={cn("flex-none text-ink-2", states[at] === "later" && "opacity-50")}
          />
          {row}
          {states[at] === "done" && <span className="sr-only">, done</span>}
          {states[at] === "now" && note && (
            <span className="ml-auto font-normal text-ink-3 tabular-nums">
              <span className="sr-only">, </span>
              {note}
            </span>
          )}
          <span
            aria-hidden="true"
            className={cn(
              "grid size-[18px] flex-none place-items-center",
              !(states[at] === "now" && note) && "ml-auto",
            )}
          >
            {states[at] === "done" && <Icon name="check" size="s" />}
            {states[at] === "now" && <Orb size={18} state="working" />}
          </span>
        </li>
      ))}
    </ol>
  );
}
