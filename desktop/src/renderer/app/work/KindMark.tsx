// A start's mark: its glyph from the app's own icon set, engraved on a tile.
import type { IconName } from "../../components/icon";
import { Plate } from "../../components/plate";

export function KindMark({ mark }: { mark: IconName }) {
  return (
    <span aria-hidden="true" data-tile-visual="" data-kind-mark={mark} className="flex flex-none">
      <Plate icon={mark} size="m" />
    </span>
  );
}
