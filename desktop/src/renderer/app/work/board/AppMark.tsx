// The mark an app wears on a board tile (the end review; V-R6): its logo, drawn as the Connectors
// page draws it, else the set's glyph for what it is (an app on this Mac, as on the Connectors
// page), else its own two-letter monogram, never the plug glyph, which reads as a
// placeholder on a tile that stands for the app itself (A-R5). 40 px leading a tile (V-R28).
// Builder A's start gallery uses the same mark; it is exported from `app/work/board`.
import type { Connector } from "../../../api/connectors";
import { Icon } from "../../../components/icon";
import { cn } from "../../../lib/utils";
import { logoOf } from "../../connectors";

export function AppMark({
  c,
}: {
  c: Pick<Connector, "id" | "connector" | "monogram" | "name" | "glyph">;
}) {
  const logo = logoOf(c.connector ?? c.id);
  const box = "grid size-10 flex-none place-items-center rounded-[10px] bg-paper text-ink-2";
  if (logo)
    return (
      <span aria-hidden="true" data-tile-visual="" data-app-logo="" className={box}>
        {/* The logo at half its box, as the Connectors page draws it. */}
        <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" className="size-5">
          <path d={logo.d} />
        </svg>
      </span>
    );
  if (c.glyph)
    return (
      <span aria-hidden="true" data-tile-visual="" data-app-glyph="" className={box}>
        <Icon name={c.glyph} size="m" />
      </span>
    );
  const letters = (c.monogram || c.name.slice(0, 2)).slice(0, 2);
  return (
    <span
      aria-hidden="true"
      data-tile-visual=""
      data-app-monogram=""
      className={cn(box, "text-meta font-medium")}
    >
      {letters}
    </span>
  );
}
