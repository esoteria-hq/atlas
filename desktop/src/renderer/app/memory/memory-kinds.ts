// The parts Memory is kept in, as the overview's leaves name them: what each holds, its icon, and
// the file a new line goes to.
import type { AddableFile, MemoryPointItem, PointKind } from "../../api/memory";
import type { IconName } from "../../components/icon";
import type { MemorySection } from "./memory-words";

export const GROUPS = [
  { key: "you", name: "You and how you work", short: "About you" },
  { key: "remembered", name: "What Atlas remembers", short: "Remembered" },
  { key: "briefs", name: "Your briefs", short: "Briefs" },
] as const;
export type Group = (typeof GROUPS)[number]["key"];

export interface Kind {
  kind: PointKind;
  group: Group;
  /** The leaf's name. */
  name: string;
  /** What one line of it is called while it is edited. */
  one: string;
  icon: IconName;
  max: number;
  /** Where a line added here is kept; none for what is only ever set in chat. */
  file?: AddableFile;
  /** A line like the ones it holds. */
  like?: string;
  /** Its own part of Everything Atlas knows. */
  section?: MemorySection;
}

/** In the order they stand on the lane. */
export const KINDS: readonly Kind[] = [
  {
    kind: "about",
    group: "you",
    name: "About you",
    one: "About you",
    icon: "person",
    max: 1200,
    file: "about",
    like: "Based in Oslo, working across Europe",
    section: "you",
  },
  {
    kind: "context",
    group: "you",
    name: "Context",
    one: "Context",
    icon: "work",
    max: 400,
    file: "context",
    like: "Closing Acme before the quarter ends",
    section: "context",
  },
  {
    kind: "preference",
    group: "you",
    name: "Preferences",
    one: "Preference",
    icon: "chat",
    max: 400,
    file: "preferences",
    like: "Never email before 8 am",
    section: "preferences",
  },
  {
    kind: "style",
    group: "you",
    name: "Your voice",
    one: "Your voice",
    icon: "mail",
    max: 400,
    file: "voice",
    like: "Never use exclamation marks",
    section: "voice",
  },
  {
    kind: "business",
    group: "remembered",
    name: "Facts",
    one: "Fact",
    icon: "book",
    max: 1200,
    file: "business",
    like: "We ship bulk cargo out of Rotterdam",
    section: "business",
  },
  {
    kind: "selling",
    group: "remembered",
    name: "How you sell",
    one: "Selling preference",
    icon: "target",
    max: 600,
    section: "sell",
  },
  {
    kind: "brief_note",
    group: "briefs",
    name: "Notes for your briefs",
    one: "Brief note",
    icon: "doc",
    max: 1000,
  },
  {
    kind: "brief_meetings",
    group: "briefs",
    name: "Which meetings get one",
    one: "Which meetings get a brief",
    icon: "cal",
    max: 0,
  },
];

export type Addable = Kind & { file: AddableFile; like: string };
const isAddable = (kind: Kind): kind is Addable => !!kind.file && !!kind.like;
/** The parts a line can be told to, most used first. */
export const ADDABLE: readonly Addable[] = KINDS.filter(isAddable);

export const kindOf = (point: Pick<MemoryPointItem, "kind">) =>
  KINDS.find((one) => one.kind === point.kind);
export const oneOf = (point: Pick<MemoryPointItem, "kind">) => kindOf(point)?.one ?? "memory";
