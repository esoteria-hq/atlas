// The one way a form asks for a time: type it as you'd say it ("9", "2:30 pm", "14:00"), or pick
// it from the list under the field. The value is "HH:MM", as the engine and a form keep it.
import { type KeyboardEvent, useId, useRef, useState } from "react";
import { cn } from "@renderer/lib/utils";
import { lengthSaid, minutesOf, timeAt, timeSaid, timeTyped } from "../../lib/time-typed";
import { nextFrame } from "../../lib/timers";
import { FIELD_LOOK } from "./field";
import { Popover, PopoverAnchor, PopoverContent } from "./popover";

const STEP = 30;
const DAY = 1440;

/** The list: every half hour of the day, or from half an hour after `after` round to it. */
const timesFrom = (after: string | undefined): string[] =>
  after === undefined
    ? Array.from({ length: DAY / STEP }, (_, i) => timeAt(i * STEP))
    : Array.from({ length: DAY / STEP - 1 }, (_, i) => timeAt(minutesOf(after) + (i + 1) * STEP));

export function TimeField({
  value,
  after,
  empty,
  disabled = false,
  className,
  onChange,
  ...named
}: {
  value: string;
  /** The start this is the end of: the list begins after it and says how long each makes it. */
  after?: string | undefined;
  /** What no time means here ("Any time"); given, the field may be left empty. */
  empty?: string | undefined;
  disabled?: boolean;
  /** Where it sits and how wide it is. */
  className?: string;
  onChange: (time: string) => void;
  id?: string;
  "aria-label"?: string;
}) {
  const [open, setOpen] = useState(false);
  // The words while they are being typed; null when the field says its value.
  const [typed, setTyped] = useState<string | null>(null);
  const [lit, setLit] = useState<string | null>(null);
  const list = useId();
  const field = useRef<HTMLInputElement>(null);
  const rows = useRef<HTMLDivElement>(null);
  const times = timesFrom(after);

  const bring = (time: string | null) => {
    setLit(time);
    nextFrame(() =>
      rows.current?.querySelector('[data-lit=""]')?.scrollIntoView({ block: "center" }),
    );
  };
  const nearest = (time: string) => {
    const gap = (one: string) => Math.abs(minutesOf(one) - minutesOf(time));
    return times.reduce((best, one) => (gap(one) < gap(best) ? one : best), times[0] ?? time);
  };
  const show = () => {
    if (disabled) return;
    setOpen(true);
    bring(value ? nearest(value) : "09:00");
  };
  const close = () => {
    setOpen(false);
    setTyped(null);
  };
  const take = (time: string) => {
    if (time !== value) onChange(time);
    close();
  };
  /** The words as they stand: a time is taken, nothing is taken where that means something, and
   * anything else puts back the time that was there. */
  const settle = () => {
    if (typed === null) return close();
    const time = timeTyped(typed, after);
    if (time) take(time);
    else if (!typed.trim() && empty !== undefined) take("");
    else close();
  };
  const onKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!open) return show();
      const from = lit ? times.indexOf(lit) : -1;
      const to = Math.min(
        times.length - 1,
        Math.max(0, from + (event.key === "ArrowDown" ? 1 : -1)),
      );
      setTyped(null);
      bring(times[to] ?? null);
    } else if (event.key === "Enter" && open) {
      event.preventDefault();
      if (typed !== null) settle();
      else if (lit) take(lit);
    } else if (event.key === "Escape" && open) {
      // The list closes and the time stays; the next Escape is the window's.
      event.preventDefault();
      event.stopPropagation();
      close();
    }
  };
  return (
    <Popover open={open} onOpenChange={(next) => !next && setOpen(false)}>
      <PopoverAnchor asChild>
        <input
          ref={field}
          {...named}
          type="text"
          role="combobox"
          autoComplete="off"
          spellCheck={false}
          aria-expanded={open}
          aria-controls={open ? list : undefined}
          aria-autocomplete="list"
          aria-activedescendant={open && lit && typed === null ? `${list}-${lit}` : undefined}
          disabled={disabled}
          placeholder={empty}
          value={typed ?? timeSaid(value)}
          onFocus={(event) => event.target.select()}
          onClick={show}
          onChange={(event) => {
            setTyped(event.target.value);
            setOpen(true);
            const time = timeTyped(event.target.value, after);
            if (time) bring(nearest(time));
          }}
          onBlur={settle}
          onKeyDown={onKey}
          className={cn(FIELD_LOOK, "h-9 px-3 text-body", className)}
        />
      </PopoverAnchor>
      <PopoverContent
        onOpenAutoFocus={(event) => event.preventDefault()}
        onCloseAutoFocus={(event) => event.preventDefault()}
        // Escape closes the list and puts back the time that was there.
        onEscapeKeyDown={() => setTyped(null)}
        onInteractOutside={(event) => {
          if (event.target === field.current) event.preventDefault();
        }}
        className="p-1"
      >
        <div
          ref={rows}
          id={list}
          role="listbox"
          aria-label="Times"
          // Dragging its scrollbar leaves the user in the field.
          onMouseDown={(event) => event.preventDefault()}
          className="flex max-h-[232px] min-w-[132px] flex-col overflow-y-auto"
        >
          {times.map((time) => (
            <div
              key={time}
              id={`${list}-${time}`}
              role="option"
              aria-selected={time === value}
              data-lit={time === lit ? "" : undefined}
              // Taken on the way down, before the field's blur puts back what was there.
              onMouseDown={(event) => {
                event.preventDefault();
                take(time);
              }}
              onMouseMove={() => setLit(time)}
              className="flex h-8 flex-none cursor-default items-center justify-between gap-6 rounded-[6px] px-2.5 text-meta whitespace-nowrap text-ink data-[lit]:bg-paper-3 aria-selected:font-medium"
            >
              {timeSaid(time)}
              {after !== undefined && (
                <span className="font-normal text-ink-3">
                  {lengthSaid((minutesOf(time) - minutesOf(after) + DAY) % DAY)}
                </span>
              )}
            </div>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  );
}
