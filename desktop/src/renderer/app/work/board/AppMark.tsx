// An app by its own mark, one colour and bare, the size of every other icon in a row: its logo,
// else its glyph, else its two-letter monogram.
import { type Connector, connectorId } from "../../../api/connectors";
import { Icon } from "../../../components/icon";
import { cn } from "../../../lib/utils";
import { AppLogo } from "../../approvals";
import { iconOf, logoOf } from "../../connectors";

const BOX = "grid size-[18px] flex-none place-items-center text-ink-2";

export function AppMark({
  c,
}: {
  c: Pick<Connector, "id" | "monogram" | "name" | "identity" | "copy">;
}) {
  const id = connectorId(c);
  if (logoOf(id) || iconOf(id))
    return (
      <span aria-hidden="true" data-tile-visual="" className={BOX}>
        <AppLogo id={id} className="size-[18px]" />
      </span>
    );
  if (c.copy?.glyph)
    return (
      <span aria-hidden="true" data-tile-visual="" data-app-glyph="" className={BOX}>
        <Icon name={c.copy.glyph} size="m" />
      </span>
    );
  const letters = (c.monogram || c.name.slice(0, 2)).slice(0, 2);
  return (
    <span
      aria-hidden="true"
      data-tile-visual=""
      data-app-monogram=""
      className={cn(BOX, "text-meta font-medium")}
    >
      {letters}
    </span>
  );
}
