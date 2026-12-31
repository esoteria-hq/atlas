// Within reach: people the user has never been in touch with, tied to someone the user has.
import { useState } from "react";
import {
  type PageLink,
  REACH_SHOWN,
  type ReachEntry,
  useWithinReach,
} from "../../api/rolodex-pages";
import { Face } from "../../components/face";
import { Button } from "../../components/ui/button";
import { WalkGroup } from "../../components/walk";
import { initials } from "./people-words";
import { linkName } from "./rolodex-words";

const LINK =
  "rounded-[6px] text-ink-2 underline decoration-hair underline-offset-[3px] [@media(hover:hover)]:hover:text-ink";

export function WithinReach({
  first,
  count,
  onOpen,
  onIntro,
}: {
  first: readonly ReachEntry[];
  count: number;
  onOpen: (link: PageLink) => void;
  onIntro: (reach: ReachEntry) => void;
}) {
  const [all, setAll] = useState(false);
  const whole = useWithinReach(count, all).data;
  if (first.length === 0) return null;
  const shown = all ? (whole ?? first) : first.slice(0, REACH_SHOWN);
  return (
    <WalkGroup
      name="Within reach"
      className="walk-rows"
      keys={
        count > REACH_SHOWN && (
          <Button variant="ghost" size="sm" onClick={() => setAll(!all)}>
            {all ? "Show fewer" : `Show all ${count}`}
          </Button>
        )
      }
    >
      {shown.map((reach) => (
        <Tile key={reach.page.path} reach={reach} onOpen={onOpen} onIntro={() => onIntro(reach)} />
      ))}
    </WalkGroup>
  );
}

function Tile({
  reach,
  onOpen,
  onIntro,
}: {
  reach: ReachEntry;
  onOpen: (link: PageLink) => void;
  onIntro: () => void;
}) {
  const name = linkName(reach.page);
  const first = reach.via[0];
  return (
    <div data-walk-item="" data-walk-name={name} className="leaf person-card flex flex-col p-4">
      <span aria-hidden="true" className="flex h-[72px] flex-none items-center">
        {first && <Face name={linkName(first)} initials={initials(linkName(first))} size="l" />}
        {/* The way in: a dotted line from who they know to who they'd meet. */}
        <span className="w-6 border-t-2 border-dotted border-ink-4" />
        <Face name={name} initials={initials(name)} size="xl" />
      </span>
      <button
        type="button"
        onClick={() => onOpen(reach.page)}
        className="mt-3 line-clamp-2 w-fit text-left text-title leading-[1.25] font-medium text-ink underline decoration-transparent underline-offset-[3px] [@media(hover:hover)]:hover:decoration-hair"
      >
        {name}
      </button>
      <span className="text-meta leading-[20px] text-ink-3">
        through{" "}
        {reach.via.map((via, i) => (
          <span key={via.path}>
            <button type="button" onClick={() => onOpen(via)} className={LINK}>
              {linkName(via)}
            </button>
            {i < reach.via.length - 1 ? ", " : ""}
          </span>
        ))}
      </span>
      {first && (
        <Button
          variant="quiet"
          size="sm"
          aria-label={`Ask for the intro to ${name}, through ${linkName(first)}`}
          onClick={onIntro}
          className="mt-auto self-start"
        >
          Ask for the intro
        </Button>
      )}
    </div>
  );
}
