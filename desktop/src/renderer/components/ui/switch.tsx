// A switch (old Atlas paper `.sw`): a paper track with a knob, ink when on.
import { cn } from "@renderer/lib/utils";

export function Switch({
  on,
  onFlip,
  label,
  disabled = false,
}: {
  on: boolean;
  onFlip: () => void;
  /** What it switches, said in full. */
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={label}
      disabled={disabled}
      onClick={onFlip}
      className={cn(
        "relative h-[22px] w-[38px] flex-none rounded-full transition-[background-color,box-shadow] duration-200 ease-paper disabled:opacity-50",
        on ? "bg-ink" : "bg-paper-3 shadow-[inset_0_0_0_1px_var(--color-hair)]",
      )}
    >
      <i
        className={cn(
          "absolute top-[3px] left-[3px] size-4 rounded-full bg-paper-2 shadow-(--shadow-sheet) transition-transform duration-200 ease-paper",
          on && "translate-x-4",
        )}
      />
    </button>
  );
}
