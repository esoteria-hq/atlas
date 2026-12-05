// The shelves several areas hold: `Under way`, `Made` and `Reads`, each opening what it shows.
import type { DocSummary } from "../../../api/documents";
import type { Meeting } from "../../../api/meetings";
import { usePeople } from "../../../api/people";
import type { Routine } from "../../../api/routines";
import { useNavigator } from "../../../store/nav";
import { openPiece, type Piece, pieceKindOf, PieceTile } from "../../make";
import { useMe } from "../../calendar";
import type { Area } from "../areas";
import type { StartedHere } from "../started-here";
import { SHELF } from "./board-words";
import type { RunProgress } from "./board-data";
import { ListTile } from "./ListTile";
import { briefOf, guestFaces, guestWords, joinsNow, MeetingTile } from "./MeetingTile";
import { ReadTile } from "./ReadTile";
import { RoutineTile } from "./RoutineTile";
import { RunningTile, runningTitle } from "./RunningTile";
import { Shelf } from "./Shelf";

/** Opens a piece as Make's gallery does; a file Make leaves out opens its document or its chat. */
export function useOpenPiece(documents: readonly Pick<DocSummary, "id" | "file">[] = []) {
  const navigator = useNavigator();
  return (piece: Pick<Piece, "id" | "versions">) => {
    const face = piece.versions[0];
    if (!face || pieceKindOf(face)) return openPiece(navigator, piece.id);
    const doc = documents.find((one) => one.file === face.id);
    if (doc) navigator.go("documents", { id: doc.id });
    else navigator.go("session", { id: face.session_id });
  };
}

export function UnderWayShelf({
  area,
  running,
  progress,
}: {
  area: Area;
  running: readonly StartedHere[];
  progress?: ReadonlyMap<string, RunProgress> | undefined;
}) {
  const navigator = useNavigator();
  return (
    <Shelf id="underWay" label={SHELF.underWay} items={running} keyOf={(one) => one.id}>
      {(one) => (
        <RunningTile
          title={runningTitle(area, one)}
          record={one}
          progress={one.session ? (progress?.get(one.session) ?? null) : null}
          onOpen={() => navigator.go("session", { id: one.session ?? undefined })}
        />
      )}
    </Shelf>
  );
}

function MadePiece({
  piece,
  now,
  onOpen,
}: {
  piece: Piece;
  now: number;
  onOpen: (piece: Piece) => void;
}) {
  if (piece.kind === "sheet")
    return <ListTile piece={piece} now={now} onOpen={() => onOpen(piece)} />;
  return <PieceTile piece={piece} now={now} showSize={false} onOpen={onOpen} />;
}

export function MadeShelf({
  made,
  now,
  documents = [],
}: {
  made: readonly Piece[];
  now: number;
  documents?: readonly DocSummary[];
}) {
  const open = useOpenPiece(documents);
  return (
    <Shelf id="made" label={SHELF.made} count items={made} keyOf={(piece) => piece.id}>
      {(piece) => <MadePiece piece={piece} now={now} onOpen={open} />}
    </Shelf>
  );
}

export function ReadsShelf({
  reads,
  now,
  arrived,
}: {
  reads: readonly DocSummary[];
  now: number;
  arrived: ReadonlySet<string>;
}) {
  const navigator = useNavigator();
  return (
    <Shelf
      id="reads"
      label={SHELF.reads}
      count
      items={reads}
      keyOf={(doc) => doc.id}
      all={() => navigator.go("documents")}
    >
      {(doc) => (
        <ReadTile
          doc={doc}
          now={now}
          arrived={arrived.has(doc.id)}
          onOpen={() => navigator.go("documents", { id: doc.id })}
        />
      )}
    </Shelf>
  );
}

export function TodayShelf({ meetings, now }: { meetings: readonly Meeting[]; now: number }) {
  const navigator = useNavigator();
  const people = usePeople(meetings.flatMap((m) => m.attendees)).data?.people ?? [];
  const me = useMe();
  return (
    <Shelf
      id="today"
      label={SHELF.today}
      count
      items={meetings}
      keyOf={(m) => m.id}
      all={() => navigator.go("calendar")}
    >
      {(meeting, i) => (
        <MeetingTile
          meeting={meeting}
          who={guestWords(meeting, people, me)}
          faces={guestFaces(meeting, people, me)}
          onOpen={() => {
            const brief = briefOf(meeting);
            if (brief) navigator.go("documents", { id: brief });
            else navigator.go("meeting", { id: meeting.id });
          }}
          joinable={i === 0 && joinsNow(meeting, now)}
          now={now}
        />
      )}
    </Shelf>
  );
}

export function RoutinesShelf({ routines, now }: { routines: readonly Routine[]; now: number }) {
  const navigator = useNavigator();
  return (
    <Shelf
      id="routines"
      label={SHELF.routines}
      count
      items={routines}
      keyOf={(r) => r.id}
      all={() => navigator.go("routines")}
    >
      {(routine) => (
        <RoutineTile
          routine={routine}
          now={now}
          onOpen={() => navigator.go("routines", { id: routine.id })}
        />
      )}
    </Shelf>
  );
}
