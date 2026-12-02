// The shelves more than one area holds (FIX-SPEC-AREAS 6): `Under way` (every area first), `Made`
// (Make's own tile, read only, RULINGS-AREAS S-3) and `Reads`. Each opens what it shows: a running
// start its chat, a piece as Make opens it, a read the document.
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

/** Opens a piece as Make's gallery does: Make, on that piece. A file Make's gallery leaves out (a
 * CSV, a markdown or text file) opens as the file opens today (S-27 (3)): its document in the
 * reader when Atlas wrote one for it, else the chat it was published in. */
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
  /** How far each chat has got, when its task says (A-R34). */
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

/** One piece in `Made`: a sheet as its first rows (S-23); anything else as Make's own tile, which
 * draws a picture whose bytes cannot be read as its cover (E-3, the live run's F3). */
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
  /** The documents read, so a file Make leaves out opens as the file does. */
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
  /** Documents whose work ended a moment ago: they open into their place. */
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

/** Today's meetings (Operations' `Today`; on Sales, those with a prospect or client, A-R25): in time
 * order, the next one carrying the Calendar's `Join` when it is under way or within 15 minutes
 * (A-R57). `All N` goes to the Calendar. */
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

/** The routines added from this area (A-R29), after `Under way`; each opens the Routines page. */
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
