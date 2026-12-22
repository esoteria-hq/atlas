// The mark an app wears on a board tile: its logo, else its glyph, else its two-letter monogram.
import { type Connector, connectorId } from "../../../api/connectors";
import { Icon } from "../../../components/icon";
import { cn } from "../../../lib/utils";
import { iconOf, logoOf } from "../../connectors";

export function AppMark({
  c,
}: {
  c: Pick<Connector, "id" | "monogram" | "name" | "identity" | "copy">;
}) {
  const logo = logoOf(connectorId(c));
  const icon = logo ? undefined : iconOf(connectorId(c));
  const box = "grid size-10 flex-none place-items-center rounded-[10px] bg-paper text-ink-2";
  if (logo)
    return (
      <span aria-hidden="true" data-tile-visual="" data-app-logo="" className={box}>
        <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" className="size-5">
          <path d={logo.d} />
        </svg>
      </span>
    );
  if (icon)
    return (
      <span aria-hidden="true" data-tile-visual="" data-app-logo="" className={box}>
        <img src={icon} alt="" className="size-5 object-contain" />
      </span>
    );
  if (c.copy?.glyph)
    return (
      <span aria-hidden="true" data-tile-visual="" data-app-glyph="" className={box}>
        <Icon name={c.copy.glyph} size="m" />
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
