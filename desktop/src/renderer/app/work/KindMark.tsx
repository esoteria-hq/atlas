// A start's mark (DESIGN-ROUND-START-TILES 2.2; FIX-SPEC-VISUAL V-R27): a glyph from the app's own
// icon set (`components/icon.tsx`: the 24-unit grid, the 1.5 stroke, round caps) at 22 px, the
// set's `l`, in ink, on the key's chalk. A mark has a size, not a share: present, at this size,
// never larger. The app ships no artwork it does not draw. Fable's condition holds: a mark is never
// shown without its title; only the start key draws one, with the title in the same button. It is
// the key's visual, so it carries the marker that proves a start key is never without one.
import { Icon, type IconName } from "../../components/icon";

/** The mark's size, px: the icon set's `l` (2.2). */
export const KIND_MARK_PX = 22;

export function KindMark({ mark }: { mark: IconName }) {
  return (
    <span
      aria-hidden="true"
      data-tile-visual=""
      data-kind-mark={mark}
      className="flex flex-none text-ink"
    >
      <Icon name={mark} size="l" />
    </span>
  );
}
