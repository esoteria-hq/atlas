// Old Atlas's icon family, its paths verbatim but the paperclip, briefcase and up-chevron (ported
// from
// old Atlas apps/desktop/src/renderer/paper/icons.tsx).
import { cn } from "@renderer/lib/utils";

const PATHS = {
  home: '<path d="M4 11.5 12 5l8 6.5"/><path d="M6.5 10v9h11v-9"/>',
  yes: '<path d="M4 12.5 9 17.5 20 6.5"/>',
  inbox: '<path d="M4 13h4.5l1.5 2.5h4l1.5-2.5H20"/><path d="M5.5 6h13L20 13v5.5H4V13z"/>',
  play: '<circle cx="12" cy="12" r="8.5"/><path d="m10 8.5 5.5 3.5-5.5 3.5z"/>',
  cal: '<rect x="4" y="5.5" width="16" height="14.5" rx="2.5"/><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4"/><circle cx="8.5" cy="14" r="0.95" fill="currentColor" stroke="none"/><circle cx="12" cy="14" r="0.95" fill="currentColor" stroke="none"/><circle cx="15.5" cy="14" r="0.95" fill="currentColor" stroke="none"/><circle cx="8.5" cy="17" r="0.95" fill="currentColor" stroke="none"/><circle cx="12" cy="17" r="0.95" fill="currentColor" stroke="none"/>',
  repeat:
    '<path d="M17 4.5 19.5 7 17 9.5"/><path d="M5 12V10a3 3 0 0 1 3-3h11.5"/><path d="M7 19.5 4.5 17 7 14.5"/><path d="M19 12v2a3 3 0 0 1-3 3H4.5"/>',
  reload: '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.5 4.5v4h-4"/>',
  people:
    '<circle cx="9" cy="8.5" r="3.5"/><path d="M3 19.5a6 6 0 0 1 12 0"/><path d="M15.5 5.2a3.5 3.5 0 0 1 0 6.6M17.5 14a6 6 0 0 1 3.5 5.5"/>',
  book: '<path d="M5 18.5V5.5A1.5 1.5 0 0 1 6.5 4H19v13.5H6.5A1.5 1.5 0 0 0 5 19a1.5 1.5 0 0 0 1.5 1.5H19"/><path d="M9 8h6"/>',
  doc: '<path d="M14 3.5H7A1.5 1.5 0 0 0 5.5 5v14A1.5 1.5 0 0 0 7 20.5h10a1.5 1.5 0 0 0 1.5-1.5V8z"/><path d="M14 3.5V8h4.5M9 12.5h6M9 16h4"/>',
  plug: '<path d="M9 3.5v4M15 3.5v4M7 7.5h10v3.5a5 5 0 0 1-10 0z"/><path d="M12 16v4.5"/>',
  puzzle:
    '<g transform="rotate(45 12 12)"><path d="M12 22v-5"/><path d="M9 8V2"/><path d="M15 8V2"/><path d="M18 8v5a4 4 0 0 1-4 4h-4a4 4 0 0 1-4-4V8Z"/></g>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19 12a7 7 0 0 0-.1-1.2l2-1.5-2-3.4-2.3.9a7 7 0 0 0-2-1.2L14.3 3h-4l-.4 2.6a7 7 0 0 0-2 1.2l-2.3-.9-2 3.4 2 1.5a7 7 0 0 0 0 2.4l-2 1.5 2 3.4 2.3-.9a7 7 0 0 0 2 1.2l.4 2.6h4l.4-2.6a7 7 0 0 0 2-1.2l2.3.9 2-3.4-2-1.5c.1-.4.1-.8.1-1.2z"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  mic: '<rect x="9" y="3.5" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5v3"/>',
  up: '<path d="M12 19V5M6 11l6-6 6 6"/>',
  right: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  left: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
  chev: '<path d="m9 6 6 6-6 6"/>',
  chevl: '<path d="m15 6-6 6 6 6"/>',
  chevu: '<path d="m6 15 6-6 6 6"/>',
  out: '<path d="M14 5h5v5M19 5l-8 8M18 14v4a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h4"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
  spark:
    '<path d="M12 3.5v4M12 16.5v4M3.5 12h4M16.5 12h4M6 6l2.8 2.8M15.2 15.2 18 18M6 18l2.8-2.8M15.2 8.8 18 6"/>',
  sales: '<path d="M4 11.5 20 4l-7.5 16-2-6.5z"/><path d="m10.5 13.5 3.5-3.5"/>',
  marketing: '<path d="M4 10v4h3l7 4.5v-13L7 10z"/><path d="M17.5 9a4 4 0 0 1 0 6"/>',
  finance:
    '<path d="M12 3.5v17M16 7.5c0-1.6-1.8-2.5-4-2.5s-4 1-4 3 2 2.6 4 3.1 4 1.1 4 3.4-1.8 3-4 3-4-.9-4-2.5"/>',
  legal:
    '<path d="M12 4v16M6 20h12M4 8h16"/><path d="M6.5 8 4 14a2.8 2.8 0 0 0 5 0zM17.5 8 15 14a2.8 2.8 0 0 0 5 0z"/>',
  research: '<circle cx="10.5" cy="10.5" r="6"/><path d="m15 15 5.5 5.5M8 10.5h5M10.5 8v5"/>',
  ops: '<path d="M4 8 12 4l8 4v8.5L12 20.5 4 16.5z"/><path d="m4 8 8 4 8-4M12 12v8.5"/>',
  work: '<rect x="4" y="4" width="7" height="7" rx="1.8"/><rect x="13" y="4" width="7" height="7" rx="1.8"/><rect x="4" y="13" width="7" height="7" rx="1.8"/><rect x="13" y="13" width="7" height="7" rx="1.8"/>',
  eng: '<path d="m9 7-5 5 5 5M15 7l5 5-5 5"/>',
  mail: '<rect x="3.5" y="5.5" width="17" height="13" rx="2"/><path d="m4 7 8 6 8-6"/>',
  chat: '<path d="M4.5 6.5a2 2 0 0 1 2-2h11a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H10l-4.5 3.5V16.5h-1z"/>',
  card: '<rect x="3.5" y="6" width="17" height="12" rx="2"/><path d="M3.5 10h17M7 14.5h3"/>',
  shield:
    '<path d="M12 21s7.5-3.5 7.5-9.5V5.5L12 3 4.5 5.5v6C4.5 17.5 12 21 12 21z"/><path d="m9 12 2 2 4-4"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  bell: '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
  headset:
    '<path d="M4.5 14v-2a7.5 7.5 0 0 1 15 0v2"/><rect x="4" y="13.5" width="4" height="6" rx="1.5"/><rect x="16" y="13.5" width="4" height="6" rx="1.5"/>',
  undo: '<path d="M8 5 4 9l4 4"/><path d="M4.5 9H14a5.5 5.5 0 0 1 0 11h-4"/>',
  pause: '<path d="M9 6v12M15 6v12"/>',
  stop: '<rect x="6.5" y="6.5" width="11" height="11" rx="1.5" fill="currentColor"/>',
  hand: '<path d="M8 13V6.5a1.5 1.5 0 0 1 3 0V11M11 10.5V5a1.5 1.5 0 0 1 3 0v5.5M14 10.5V6.5a1.5 1.5 0 0 1 3 0V14a6 6 0 0 1-6 6h-.6a5 5 0 0 1-4-2L4 14.2a1.5 1.5 0 0 1 2.3-1.9L8 14"/>',
  lock: '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/>',
  key: '<rect x="3.5" y="7" width="17" height="10" rx="2.5"/><path d="M7 12h.01M10.5 12h.01M14 12h.01M7 14.5h10"/>',
  bolt: '<path d="M13 3.5 5.5 13H12l-1 7.5L18.5 11H12z"/>',
  layers: '<path d="m12 4 8.5 4.5L12 13 3.5 8.5z"/><path d="m3.5 12.5 8.5 4.5 8.5-4.5"/>',
  browser:
    '<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M3.5 9h17M6.5 7h.01M9 7h.01"/>',
  dashboard:
    '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M3.5 9.5h17M9.5 19.5v-10"/>',
  term: '<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="m7.5 10 2.5 2-2.5 2M12 14.5h4"/>',
  scale: '<path d="M4 20h16"/><path d="M7 20V11M12 20V5M17 20v-6"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7L11.5 6.8"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1.5-1.5"/>',
  file: '<path d="M6 3.5h8l4 4v13H6z"/><path d="M14 3.5v4h4"/>',
  folder:
    '<path d="M3.5 6.5A1.5 1.5 0 0 1 5 5h4.5l2 2.5H19a1.5 1.5 0 0 1 1.5 1.5v9a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 18z"/>',
  clip: '<path d="m19 11.5-7.4 7.4a4.5 4.5 0 0 1-6.4-6.4l7.8-7.8a3 3 0 0 1 4.3 4.3l-7.8 7.8a1.5 1.5 0 0 1-2.1-2.1l7.1-7.1"/>',
  upload: '<path d="M12 15.5V4.5M7.5 9 12 4.5 16.5 9"/><path d="M4.5 15v4.5h15V15"/>',
  download: '<path d="M12 4.5v11M7.5 11 12 15.5 16.5 11"/><path d="M4.5 15v4.5h15V15"/>',
  wave: '<path d="M3 12h2M7 8v8M11 5v14M15 9v6M19 11v2"/>',
  phone: '<rect x="7" y="3" width="10" height="18" rx="2.5"/><path d="M11 17.5h2"/>',
  slack:
    '<rect x="4" y="10" width="7" height="3" rx="1.5"/><rect x="13" y="11" width="7" height="3" rx="1.5"/><rect x="10" y="4" width="3" height="7" rx="1.5"/><rect x="11" y="13" width="3" height="7" rx="1.5"/>',
  sun: '<circle cx="12" cy="12" r="3.5"/><path d="M12 3.5v2M12 18.5v2M3.5 12h2M18.5 12h2M6 6l1.4 1.4M16.6 16.6 18 18M6 18l1.4-1.4M16.6 7.4 18 6"/>',
  moon: '<path d="M19 14.5A7.5 7.5 0 0 1 9.5 5a7.5 7.5 0 1 0 9.5 9.5z"/>',
  flag: '<path d="M6 20.5V4.5M6 5h11l-2 4 2 4H6"/>',
  help: '<circle cx="12" cy="12" r="8.5"/><path d="M9.6 9.4a2.5 2.5 0 0 1 4.8.9c0 1.6-2.4 2.1-2.4 3.6"/><path d="M12 16.9h.01"/>',
  target: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><path d="M12 12h.01"/>',
  trend: '<path d="M4 16.5 9.5 11l3.5 3.5 7-7"/><path d="M15 7.5h5v5"/>',
  cut: '<circle cx="6.5" cy="17" r="2.5"/><circle cx="6.5" cy="7" r="2.5"/><path d="M8.5 8.5 19 18M8.5 15.5 19 6"/>',
  grid: '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
  list: '<path d="M8 7h12M8 12h12M8 17h12M4 7h.01M4 12h.01M4 17h.01"/>',
  panel: '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M9.5 4.5v15"/>',
  panelRight: '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M14.5 4.5v15"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  more: '<path stroke-width="3" d="M5.5 12h.01M12 12h.01M18.5 12h.01"/>',
  thup: '<path d="M7.5 11 11 3.5a2 2 0 0 1 2 2V9h5.3a2 2 0 0 1 2 2.3l-1.2 7a2 2 0 0 1-2 1.7H7.5z"/><path d="M4 11h3.5v9H4z"/>',
  thdn: '<path d="M16.5 13 13 20.5a2 2 0 0 1-2-2V15H5.7a2 2 0 0 1-2-2.3l1.2-7A2 2 0 0 1 6.9 4h9.6z"/><path d="M20 13h-3.5V4H20z"/>',
  globe:
    '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.5 3.5 5.5 3.5 8.5s-1 6-3.5 8.5c-2.5-2.5-3.5-5.5-3.5-8.5s1-6 3.5-8.5z"/>',
  hash: '<path d="M9 4 7.5 20M16.5 4 15 20M4.5 9h15M4 15h15"/>',
  computer: '<rect x="3.5" y="5" width="17" height="11" rx="1.5"/><path d="M2 19h20"/>',
  crm: '<rect x="4" y="4.5" width="16" height="15" rx="2"/><circle cx="10" cy="10.5" r="2.5"/><path d="M6.5 16.5a3.5 3.5 0 0 1 7 0M15 9h2.5M15 12.5h2.5"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.8h.01"/>',
  alert: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V13M12 16.2h.01"/>',
  copy: '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/>',
  pin: '<path d="M9 4.5h6M10 4.5v5l-3.5 4h11L14 9.5v-5M12 13.5v6"/>',
  pen: '<path d="M4.5 19.5 5.5 15 15.5 5a2.1 2.1 0 0 1 3 3l-10 10z"/><path d="m13.5 7 3 3"/>',
  trash:
    '<path d="M4.5 7h15M9.5 7V5a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v2M6.5 7l1 12.5a1 1 0 0 0 1 .9h7a1 1 0 0 0 1-.9l1-12.5"/>',
  camera:
    '<rect x="3.5" y="6.5" width="17" height="13" rx="2"/><path d="m8 6.5 1.5-3h5l1.5 3"/><circle cx="12" cy="13" r="3.5"/>',
  collapse: '<path d="M19.5 10H14V4.5M4.5 14H10v5.5M14 10l6-6M10 14l-6 6"/>',
  expand: '<path d="M14 4.5h5.5V10M10 19.5H4.5V14M19.5 4.5l-6 6M4.5 19.5l6-6"/>',
} as const;

export type IconName = keyof typeof PATHS;

export const isIconName = (name: string): name is IconName => Object.hasOwn(PATHS, name);

const SIZES = { xs: 13, s: 16, m: 18, l: 22, xl: 28 } as const;

/** A line about as heavy on screen at every size (1.05 to 1.25 px), so a small mark isn't a faint
 * one. */
const STROKES: Readonly<Record<keyof typeof SIZES, number>> = {
  xs: 1.9,
  s: 1.7,
  m: 1.6,
  l: 1.5,
  xl: 1.4,
};

export type IconSize = keyof typeof SIZES;

/** One icon, decorative: the words beside it name what it means. */
export function Icon({
  name,
  size = "m",
  className,
}: {
  name: IconName;
  size?: IconSize | undefined;
  className?: string | undefined;
}) {
  return drawIcon({ name, size, stroke: STROKES[size], className });
}

/**
 * An icon's drawing: a family's own drawing and stroke where it has them, else this file's. A plain
 * function, so a family's icon is one component render as `Icon` is. */
export function drawIcon({
  name,
  size,
  drawing,
  stroke,
  className,
}: {
  name: IconName;
  size: IconSize;
  /** Constant path data from this file or a family's own, never anyone's text. */
  drawing?: string | undefined;
  stroke: number;
  className?: string | undefined;
}) {
  const px = SIZES[size];
  return (
    <svg
      className={cn("inline-block flex-none", className)}
      width={px}
      height={px}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={stroke}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      data-icon={name}
      // Constant path data from this file or a family's, never anyone's text.
      dangerouslySetInnerHTML={{ __html: drawing ?? PATHS[name] }}
    />
  );
}
