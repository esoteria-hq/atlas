// Where the main window can go (old Atlas apps/desktop/src/renderer/lib/atlas-nav.ts).
import { type GoItem, isGoPage } from "../../../preload/bridge";
import type { IconName } from "../../components/icon";
import type { PageView } from "../window-pages";
import { AREAS, type Area, DRAWN, MORE_ROW } from "../work/areas";

/** Every place the window can go, each added by the `page.ts` that draws it:
 * `declare module "../shell/nav" { interface Places { calendar: typeof pages.calendar } }`. */
export interface Places {
  [id: string]: PageView;
}

export type Section = keyof {
  [K in keyof Places as string extends K ? never : number extends K ? never : K]: Places[K];
};

export interface Destination {
  section: Section;
  label: string;
  icon: IconName;
}

export const DAY: readonly Destination[] = [
  { section: "home", label: "Home", icon: "home" },
  { section: "approvals", label: "Needs you", icon: "yes" },
];

export const MOST_WORK_ROWS = 5;

const areaPlace = (area: Area): Destination => ({
  section: area.id,
  label: area.label,
  icon: area.icon,
});

export function workRows(drawn: readonly Area[]): Destination[] {
  const rows = drawn.slice(0, MOST_WORK_ROWS).map(areaPlace);
  if (drawn.length > MOST_WORK_ROWS) rows.push({ section: "work", ...MORE_ROW });
  return rows;
}

export const WORK: readonly Destination[] = workRows(DRAWN);

export const RECORDS: readonly Destination[] = [
  { section: "calendar", label: "Calendar", icon: "cal" },
  { section: "rolodex", label: "Rolodex", icon: "people" },
  { section: "routines", label: "Routines", icon: "repeat" },
];

export const PAGES: readonly Destination[] = [...DAY, ...WORK, ...RECORDS];

/**
 * The Go keys, fixed over every area, drawn or not, so a key never moves: index 0 to 9 is ⌘1 to ⌘9,
 * then ⌘0.
 */
export const GO_KEYS: readonly { section: Section; key: string; drawn: boolean }[] = [
  ...DAY.map((page) => ({ section: page.section, drawn: true })),
  ...AREAS.map((area) => ({ section: area.id, drawn: area.rail })),
  ...RECORDS.map((page) => ({ section: page.section, drawn: true })),
]
  .slice(0, 10)
  .map((place, i) => ({ ...place, key: String((i + 1) % 10) }));

export const GO_MENU: readonly GoItem[] = GO_KEYS.flatMap((place) => {
  const page = PAGES.find((each) => each.section === place.section);
  const { section } = place;
  return place.drawn && page && isGoPage(section)
    ? [{ page: section, label: page.label, key: place.key }]
    : [];
});

export const ACCOUNT_MENU: readonly Destination[] = [
  { section: "trail", label: "What Atlas did", icon: "layers" },
  { section: "connectors", label: "Connectors", icon: "plug" },
  { section: "settings", label: "Settings", icon: "gear" },
];

export const ELSEWHERE: readonly Destination[] = [
  { section: "documents", label: "Documents", icon: "doc" },
  { section: "memory", label: "What Atlas knows", icon: "book" },
];

export const EVERY_PAGE: readonly Destination[] = [...PAGES, ...ACCOUNT_MENU, ...ELSEWHERE];

const OFF_RAIL: Partial<Record<Section, string>> = {
  approvals: "Needs you",
  session: "Session",
  meeting: "Meeting",
  person: "Person",
  company: "Company",
  deal: "Deal",
  topic: "Topic",
  onboarding: "Welcome",
  grants: "Permissions",
  signedOut: "Signed out",
  plan: "Your plan",
  settingUpHere: "Setting up",
  connectElsewhere: "Connect",
};

/** Takeovers: no rail, no bar, no swipe or Escape-back, and never a place Back
 * returns to. */
export const TAKEOVERS: readonly Section[] = [
  "onboarding",
  "grants",
  "signedOut",
  "plan",
  "settingUpHere",
  "connectElsewhere",
];

/** Pages that keep their place while the user opens and closes something inside them. */
export const KEEPS_ITS_PLACE: readonly Section[] = ["trail", "settings", "make"];

export const RAIL_PARENT: Partial<Record<Section, Section>> = {
  documents: "home",
  memory: "settings",
  meeting: "calendar",
  person: "rolodex",
  company: "rolodex",
  deal: "rolodex",
  topic: "rolodex",
};

export function sectionLabel(section: Section): string {
  const page = EVERY_PAGE.find((d) => d.section === section);
  return page?.label ?? OFF_RAIL[section] ?? section;
}
