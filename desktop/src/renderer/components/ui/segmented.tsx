import { useId, type ReactNode } from "react";
import { cn } from "@renderer/lib/utils";
import { Lamp } from "../lamp";

/** One choice out of a few, in a form or a row: the page tabs' tray, a little smaller. */
export function Segmented<T extends string>({
  label,
  value,
  options,
  size = "md",
  disabled = false,
  onChange,
}: {
  label: string;
  value: T;
  /** `name` says a choice drawn as an icon alone. */
  options: readonly { value: T; label: ReactNode; name?: string; count?: number }[];
  size?: "sm" | "md";
  disabled?: boolean;
  onChange: (next: T) => void;
}) {
  const tray = useId();
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="inline-flex max-w-full flex-wrap items-center gap-0.5 rounded-[10px] bg-paper-3 p-[3px]"
    >
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            role="radio"
            aria-checked={active}
            aria-label={opt.name}
            title={opt.name}
            disabled={disabled}
            onClick={() => !active && onChange(opt.value)}
            className={cn(
              "relative rounded-[6px] font-medium whitespace-nowrap transition-colors duration-150",
              size === "sm" ? "px-2.5 py-1 text-faint" : "px-3 py-1 text-meta",
              active ? "text-paper-2" : "text-ink-3 hover:text-ink",
            )}
          >
            {active && <Lamp group={tray} className="tab-key rounded-[6px]" />}
            <span className="relative">{opt.label}</span>
            {opt.count !== undefined && (
              <>
                {" "}
                <span
                  className={cn("relative text-[11px]", active ? "text-paper-2/70" : "text-ink-3")}
                >
                  {opt.count}
                </span>
              </>
            )}
          </button>
        );
      })}
    </div>
  );
}
