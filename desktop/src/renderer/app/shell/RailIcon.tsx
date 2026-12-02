// The rail's own glyphs, from the sidebar mockup: its rows', keys' and menus' icons, drawn larger on
// old Atlas's grid at a 1.7 stroke. They live beside the rail, not in `components/icon.tsx`, so only
// the rail and the menus it opens draw them; every other page keeps old Atlas's set.
import { drawIcon, type IconName, type IconSize } from "../../components/icon";

/** The mockup's drawings; a name it doesn't draw is old Atlas's drawing at the rail's stroke. */
const RAIL_PATHS: Partial<Record<IconName, string>> = {
  home: '<path d="M3.5 10.5 12 3.5l8.5 7V20h-5.5v-6h-6v6H3.5z"/>',
  yes: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  work: '<rect x="3" y="7" width="18" height="13" rx="2.2"/><path d="M9 7V5.2c0-.7.5-1.2 1.2-1.2h3.6c.7 0 1.2.5 1.2 1.2V7M3 12.5h18"/>',
  cal: '<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
  people:
    '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.5-3.5 3.2-5.5 6.5-5.5s6 2 6.5 5.5M16 4.8a3.5 3.5 0 0 1 0 6.4M18 14.8c2 .7 3.2 2.5 3.5 5.2"/>',
  repeat: '<path d="M4 11V9a3 3 0 0 1 3-3h12l-3-3M20 13v2a3 3 0 0 1-3 3H5l3 3"/>',
  pen: '<path d="M4 20l4-1 11-11-3-3L5 16z"/>',
  sales: '<path d="M21 3 10 14M21 3l-7 18-4-7-7-4z"/>',
  marketing: '<path d="M3.5 10v4h3.5l6 4V6l-6 4z"/><path d="M17 9a4 4 0 0 1 0 6"/>',
  finance:
    '<path d="M12 3v18M16.5 7.5C16 6 14.5 5 12 5S7.5 6.2 7.5 8s1.5 2.6 4.5 3.2 4.5 1.5 4.5 3.3-2 3-4.5 3-4.2-1-4.7-2.5"/>',
  ops: '<path d="M3 7.5 12 3l9 4.5v9L12 21l-9-4.5z"/><path d="M3 7.5 12 12l9-4.5M12 12v9"/>',
  layers: '<path d="M12 3 2.5 8 12 13l9.5-5z"/><path d="M2.5 12.5 12 17.5l9.5-5"/>',
  plug: '<path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1"/>',
  panel: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M9 4v16"/>',
  chevu: '<path d="M7 15l5-5 5 5"/>',
};

/** One of the rail's icons, decorative: the words beside it name what it means. */
export function RailIcon({
  name,
  size = "m",
  className,
}: {
  name: IconName;
  size?: IconSize;
  className?: string;
}) {
  return drawIcon({ name, size, drawing: RAIL_PATHS[name], stroke: 1.7, className });
}

/** The pause bars a rail row or menu item wears while Atlas is stopped on the user there, the
 * mark Needs you's stopped rows wear, so "stopped on you" is one mark across the app. Never on a
 * row that is only new. */
export function StoppedMark() {
  return drawIcon({
    name: "pause",
    size: "xs",
    stroke: 1.5,
    className: "size-2.5 flex-none text-ink",
  });
}
