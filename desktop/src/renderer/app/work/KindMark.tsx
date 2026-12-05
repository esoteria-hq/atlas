// A start's mark: a glyph from the app's own icon set at 22 px, in ink, on the key's chalk.
import { Icon, type IconName } from "../../components/icon";

/** The mark's size in px: the icon set's `l`. */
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
