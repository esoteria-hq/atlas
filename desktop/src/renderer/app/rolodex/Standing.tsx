// How things stand with someone, said in one wording and drawn one way on every page: a debt is a
// dark key with a flag, a reply they wait for is an outline with an envelope, and anything else is
// plain words.
import { Icon, type IconName } from "../../components/icon";
import type { Light } from "../../lib/lights";
import { cn } from "../../lib/utils";
import { type StandingKind, standingOf } from "./rolodex-words";
import "./standing.css";

const LOOKS: Readonly<Partial<Record<StandingKind, { icon: IconName; light?: Light }>>> = {
  owes: { icon: "flag", light: "amber" },
  reply: { icon: "mail", light: "night" },
  quiet: { icon: "moon" },
};

export function Standing({
  entry,
  now,
  zone,
  words,
  plain = false,
  className,
}: {
  entry: Parameters<typeof standingOf>[0];
  now: number;
  zone: string | undefined;
  /** In place of its own words: the thing owed itself, once it is known. */
  words?: string | null | undefined;
  /** In a dense list: its icon in its ink and the words, with no box. */
  plain?: boolean;
  className?: string | undefined;
}) {
  const standing = standingOf(entry, now, zone);
  if (!standing) return null;
  const { kind } = standing;
  const look = LOOKS[kind];
  const yours = kind === "owes" || kind === "reply";
  return (
    <span
      data-standing={kind}
      data-light={look?.light}
      data-your-move={yours ? "" : undefined}
      className={cn("standing", yours && !plain && "standing-chip", className)}
    >
      {look && <Icon name={look.icon} size="s" solid={yours} className="flex-none" />}
      <span className="truncate">{words || standing.words}</span>
    </span>
  );
}
