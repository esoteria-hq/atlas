// `Atlas noticed`: what the engine saw in this user's own work and offers to do on a schedule, two
// at most, in the engine's order; the rest wait their turn. Each is the card Routines suggests it
// on, with the same keys, and one settled here is settled there. It leaves the lane at once, before
// the engine answers. With nothing noticed it is not drawn at all.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { RoutineSuggestion } from "../../api/routines";
import { WalkGroup } from "../../components/walk";
import { nextFrame } from "../../lib/timers";
import { useNavigator } from "../../store/nav";
import { useSuggestionMoves } from "../routines";
import { SuggestedCard } from "../shared-cards";
import { addedRecord, noteAdded } from "./added-here";
import type { Area } from "./areas";
import { SECTION } from "./work-words";

export const MOST_NOTICED = 2;

export function Noticed({
  area,
  openings,
}: {
  area: Area;
  openings: readonly RoutineSuggestion[];
}) {
  const navigator = useNavigator();
  const queries = useQueryClient();
  const offers = useSuggestionMoves();
  const [settled, setSettled] = useState<readonly string[]>([]);
  const shown = openings.filter((one) => !settled.includes(one.id)).slice(0, MOST_NOTICED);
  if (!shown.length) return null;
  const leave = (one: RoutineSuggestion) => {
    setSettled((was) => [...was, one.id]);
    // The key pressed goes with its card: focus goes to the next one, else to the lane's first.
    const page = document.activeElement?.closest("[data-area-page]");
    if (!page) return;
    nextFrame(() => {
      const next =
        page.querySelector<HTMLElement>("[data-noticed] [data-roving]") ??
        page.querySelector<HTMLElement>("[data-roving]:not([disabled])");
      next?.focus({ preventScroll: true });
    });
  };
  const moves = {
    busy: offers.busy,
    add: (one: RoutineSuggestion) => {
      noteAdded(queries, addedRecord(area.id, one));
      offers.add(one);
      leave(one);
    },
    dismiss: (one: RoutineSuggestion) => {
      offers.dismiss(one);
      leave(one);
    },
    // Its words are changed where a routine is written.
    change: () => navigator.go("routines"),
  };
  return (
    <div data-noticed="" className="contents">
      <WalkGroup name={SECTION.noticed}>
        <ul className="m-0 flex list-none gap-3 p-0">
          {shown.map((one) => (
            <SuggestedCard
              key={one.id}
              s={one}
              area={area}
              moves={moves}
              speaks={shown.length === 1}
            />
          ))}
        </ul>
      </WalkGroup>
    </div>
  );
}
