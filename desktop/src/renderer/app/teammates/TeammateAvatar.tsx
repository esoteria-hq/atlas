// A teammate's mark: a figure of ink dots on a pale disc (`teammate-marks.ts`). It turns while they
// work, as the orb does. Its name always stands beside it, so it is hidden from a screen reader.
import { cn } from "../../lib/utils";
import { markOf, TEAMMATE_MARKS, type TeammateMarkId } from "./teammate-marks";

const SIZE_CLASS = {
  xs: "size-4",
  sm: "size-5",
  md: "size-6",
  lg: "size-8",
  xl: "size-11",
} as const;

export function TeammateAvatar({
  color,
  size = "sm",
  working = false,
  bead = false,
  className,
}: {
  /** The mark's stored id (`avatar_color`). */
  color?: string | null | undefined;
  size?: keyof typeof SIZE_CLASS | undefined;
  working?: boolean | undefined;
  /** Atlas themself: the orb's own bead of dark glass, small and still. */
  bead?: boolean | undefined;
  className?: string | undefined;
}) {
  const id = markOf(color);
  const mark = TEAMMATE_MARKS.find((one) => one.id === id) ?? TEAMMATE_MARKS[0];
  return (
    <span
      aria-hidden="true"
      data-teammate-mark={id}
      data-avatar-size={size}
      className={cn(
        "inline-grid flex-none place-items-center rounded-full",
        bead ? "bead" : "bg-paper-3 text-ink",
        SIZE_CLASS[size],
        className,
      )}
    >
      <svg
        viewBox="-12 -12 24 24"
        fill="currentColor"
        data-teammate-working={working ? "" : undefined}
        className={cn(
          "size-full",
          working && "animate-[spin_6s_linear_infinite] motion-reduce:animate-none",
        )}
      >
        {mark.dots.map(([x, y, r]) => (
          <circle key={`${x},${y}`} cx={x.toFixed(2)} cy={y.toFixed(2)} r={r} />
        ))}
      </svg>
    </span>
  );
}

/** Pick a teammate's mark: the ten in a row, one chosen. */
export function MarkPicker({
  value,
  onChange,
}: {
  value: TeammateMarkId;
  onChange: (next: TeammateMarkId) => void;
}) {
  return (
    <div
      className="flex flex-wrap items-center justify-between gap-1"
      role="group"
      aria-label="Mark"
    >
      {TEAMMATE_MARKS.map((mark) => (
        <button
          key={mark.id}
          type="button"
          data-raw="chip"
          aria-label={mark.label}
          aria-pressed={value === mark.id}
          title={mark.label}
          onClick={() => onChange(mark.id)}
          className={cn(
            "grid flex-none place-items-center rounded-full p-0.5 outline-none hover:shadow-edge focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ink",
            value === mark.id && "ring-[1.5px] ring-ink",
          )}
        >
          <TeammateAvatar color={mark.id} size="md" />
        </button>
      ))}
    </div>
  );
}
