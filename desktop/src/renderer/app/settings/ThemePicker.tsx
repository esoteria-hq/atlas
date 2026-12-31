// The theme, chosen by its picture: a small window of each, drawn in that theme's own paper and
// ink whatever the app wears now. System is Light and Dark, parted along the Seam.
import { useId } from "react";
import { Lamp } from "../../components/lamp";
import { cn } from "../../lib/utils";
import { wipeFrom } from "../../lib/wipe";
import { type ThemeChoice, useTheme } from "../../store/theme";

/** Each theme's ground, sheet, tray, ink and edge, as `main-window.css` sets them: a picture of a
 * theme can't borrow the one the app is in. */
const LOOKS = {
  light: { ground: "#f3f2f4", sheet: "#ffffff", tray: "#edebf0", ink: "#121117" },
  dark: { ground: "#09090d", sheet: "#121117", tray: "#272531", ink: "#edebf0" },
  obsidian: { ground: "#000000", sheet: "#0d0d0f", tray: "#1e1e21", ink: "#f4f4f5" },
} as const;

const CHOICES: readonly { value: ThemeChoice; label: string }[] = [
  { value: "system", label: "System" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
  { value: "obsidian", label: "Obsidian" },
];

/** The app in miniature: its rail, its sheet, the ask box and rows. */
function Miniature({ look }: { look: (typeof LOOKS)[keyof typeof LOOKS] }) {
  return (
    <>
      <rect width="160" height="96" fill={look.ground} />
      <rect x="10" y="14" width="22" height="5" rx="2.5" fill={look.ink} opacity="0.85" />
      {[28, 37, 46].map((y) => (
        <rect key={y} x="10" y={y} width="17" height="3" rx="1.5" fill={look.ink} opacity="0.28" />
      ))}
      <path d="M42 12a6 6 0 0 1 6-6h112v90H42z" fill={look.sheet} />
      <rect x="56" y="22" width="34" height="7" rx="3.5" fill={look.ink} />
      <rect x="56" y="40" width="90" height="15" rx="5" fill={look.tray} />
      {[66, 77, 88].map((y, i) => (
        <g key={y} fill={look.ink}>
          <circle cx="60" cy={y} r="3.2" opacity="0.8" />
          <rect x="68" y={y - 1.5} width={[52, 38, 46][i]} height="3" rx="1.5" opacity="0.28" />
        </g>
      ))}
    </>
  );
}

function Picture({ choice }: { choice: ThemeChoice }) {
  const half = useId();
  return (
    <svg viewBox="0 0 160 96" aria-hidden="true" className="block w-full">
      <Miniature look={LOOKS[choice === "system" ? "light" : choice]} />
      {choice === "system" && (
        <>
          <clipPath id={half}>
            <path d="M104 0h56v96H56z" />
          </clipPath>
          <g clipPath={`url(#${half})`}>
            <Miniature look={LOOKS.dark} />
          </g>
        </>
      )}
    </svg>
  );
}

export function ThemePicker() {
  const { choice, setTheme } = useTheme();
  return (
    <div
      role="radiogroup"
      aria-label="Theme"
      data-ui-anchor="appearance"
      className="grid grid-cols-4 gap-3 max-[560px]:grid-cols-2"
    >
      {CHOICES.map(({ value, label }) => {
        const on = value === choice;
        return (
          <button
            key={value}
            type="button"
            data-raw="card"
            role="radio"
            aria-checked={on}
            onClick={(event) => !on && wipeFrom(event.currentTarget, () => setTheme(value))}
            className="relative flex flex-col gap-2 rounded-paper-2 p-1.5 pb-2.5 text-center text-meta font-medium transition-transform duration-150 ease-paper active:scale-[0.98] motion-reduce:active:scale-100"
          >
            {on && <Lamp group="theme" className="rounded-paper-2" />}
            <span
              className={cn(
                "relative block overflow-hidden rounded-[10px]",
                on ? "ring-[1.5px] ring-ink" : "shadow-edge",
              )}
            >
              <Picture choice={value} />
            </span>
            <span className={cn("relative", on ? "text-ink" : "text-ink-3")}>{label}</span>
          </button>
        );
      })}
    </div>
  );
}
