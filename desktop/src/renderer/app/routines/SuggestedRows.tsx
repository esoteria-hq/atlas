// Suggested on Routines' lane: each routine Atlas suggests as its card.
import { useState } from "react";
import type { RoutineSuggestion } from "../../api/routines";
import { areaById } from "../work";
import { CardGroup } from "./CardGroup";
import { focusOn } from "./focus-on";
import { PAGE_WORDS } from "./routine-words";
import { SuggestedCard, type SuggestionMoves } from "./SuggestedCard";

export function Suggested({
  list,
  moves,
}: {
  list: readonly RoutineSuggestion[];
  moves: SuggestionMoves;
}) {
  const [inRow, setInRow] = useState<string | null>(null);
  if (list.length === 0) return null;
  const spoken = list.length === 1 ? list[0]?.id : inRow;
  return (
    <CardGroup name={PAGE_WORDS.suggested} anchor="suggested" count={list.length}>
      {list.map((s) => (
        <SuggestedCard
          key={s.id}
          s={s}
          area={s.area ? areaById(s.area) : null}
          moves={{
            ...moves,
            dismiss: (gone) => {
              moves.dismiss(gone);
              nextAfter(list, gone);
            },
          }}
          speaks={spoken === s.id}
          onFocus={() => setInRow(s.id)}
          onBlur={(event) => {
            const to = event.relatedTarget;
            if (to instanceof Node && !event.currentTarget.contains(to))
              setInRow((was) => (was === s.id ? null : was));
          }}
        />
      ))}
    </CardGroup>
  );
}

/** Its card gone with it, focus is on the one beside. */
function nextAfter(list: readonly RoutineSuggestion[], gone: RoutineSuggestion) {
  const at = list.indexOf(gone);
  focusOn((list[at + 1] ?? list[at - 1])?.id);
}
