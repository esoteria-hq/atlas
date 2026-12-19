// Within reach: people the user has never been in touch with, tied to someone the user has.
import { type Ref, useState } from "react";
import {
  type PageLink,
  REACH_SHOWN,
  type ReachEntry,
  useWithinReach,
} from "../../api/rolodex-pages";
import { Icon } from "../../components/icon";
import { Section } from "../../components/page";
import { Button } from "../../components/ui/button";
import { initials } from "./people-words";
import { linkName } from "./rolodex-words";

const LINK =
  "rounded-[6px] text-ink-2 underline decoration-hair underline-offset-[3px] [@media(hover:hover)]:hover:text-ink";

export function WithinReach({
  first,
  count,
  onOpen,
  onIntro,
  sectionRef,
}: {
  first: readonly ReachEntry[];
  count: number;
  onOpen: (link: PageLink) => void;
  onIntro: (reach: ReachEntry) => void;
  sectionRef?: Ref<HTMLDivElement> | undefined;
}) {
  const [all, setAll] = useState(false);
  const whole = useWithinReach(count, all).data;
  if (first.length === 0) return null;
  const shown = all ? (whole ?? first) : first.slice(0, REACH_SHOWN);
  return (
    <div ref={sectionRef} tabIndex={-1} className="outline-none">
      <Section
        label="Within reach"
        right={
          count > REACH_SHOWN && (
            <Button variant="ghost" size="sm" onClick={() => setAll(!all)}>
              {all ? "Show fewer" : `Show all ${count}`}
            </Button>
          )
        }
      >
        <div className="grid grid-cols-2 gap-3.5 max-[760px]:grid-cols-1">
          {shown.map((reach) => (
            <Tile
              key={reach.page.path}
              reach={reach}
              onOpen={onOpen}
              onIntro={() => onIntro(reach)}
            />
          ))}
        </div>
      </Section>
    </div>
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
    <div className="flex flex-col gap-2.5 rounded-paper-2 bg-paper-2 p-sheet shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
      <div className="flex items-center gap-2.5">
        <span
          aria-hidden="true"
          className="grid size-7 flex-none place-items-center rounded-full bg-paper-3 text-[max(10px,0.6875rem)] text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
        >
          {initials(name)}
        </span>
        <button type="button" onClick={() => onOpen(reach.page)} className={`${LINK} font-medium`}>
          {name}
        </button>
      </div>
      <div className="mt-auto flex flex-wrap items-center gap-x-2 gap-y-1 text-faint text-ink-3">
        <Icon name="link" size="xs" />
        <span>through</span>
        {reach.via.map((via, i) => (
          <span key={via.path}>
            <button type="button" onClick={() => onOpen(via)} className={LINK}>
              {linkName(via)}
            </button>
            {i < reach.via.length - 1 ? "," : ""}
          </span>
        ))}
        {first && (
          <Button
            variant="ghost"
            size="sm"
            aria-label={`Ask for the intro to ${name}, through ${linkName(first)}`}
            onClick={onIntro}
            className="ml-auto max-[760px]:ml-0"
          >
            Ask for the intro
          </Button>
        )}
      </div>
    </div>
  );
}
