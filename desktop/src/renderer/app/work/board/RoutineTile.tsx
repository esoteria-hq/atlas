// A routine shown as itself (A-R29): a routine the user added from this area's `Atlas noticed`, as a
// face tile: its name, then the repeat glyph at 13 px and its cadence (DESIGN-ROUND-START-TILES
// 2.5: no mark leads it, since the shelf's own glyph on every tile only repeats its name), when it
// runs next in the Routines page's own words, and how many times it ran this week. It opens the Routines page on it. Before this
// shelf a routine vanished from the page the moment the user added it; routines made elsewhere wait
// on V71.
import type { Routine } from "../../../api/routines";
import { Icon } from "../../../components/icon";
import { nextWhen } from "../../routines";
import { ROUTINE } from "./board-words";
import { BoardTile, FaceFace } from "./Tile";

export function RoutineTile({
  routine,
  now,
  onOpen,
}: {
  routine: Routine;
  now: number;
  onOpen: () => void;
}) {
  const next = routine.next ? nextWhen(routine.next, new Date(now)) : "";
  const nextSaid = next ? ROUTINE.next(next) : null;
  const runs = ROUTINE.runs(routine.runs.length);
  return (
    <BoardTile
      tile="routine"
      face
      id={routine.id}
      label={routine.name}
      description={[routine.cadence, nextSaid, runs].filter(Boolean).join(", ")}
      onOpen={onOpen}
    >
      <FaceFace
        name={routine.name}
        line={
          <span className="inline-flex items-center gap-1">
            <Icon name="repeat" size="xs" />
            {routine.cadence}
          </span>
        }
        footLeft={nextSaid}
        footRight={<span className="tabular-nums">{runs}</span>}
      />
    </BoardTile>
  );
}
