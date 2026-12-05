// A routine the user added from this area's `Atlas noticed`, as a tile that opens Routines on it.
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
