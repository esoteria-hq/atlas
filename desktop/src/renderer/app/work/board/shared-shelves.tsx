// The shelves more than one area's board holds (FIX-SPEC-AREAS 6): `Made` (Make's own tile, read
// only, RULINGS-AREAS S-3) and `Reads`. Each opens what it shows: a piece as Make opens it, a read
// the document.
import type { DocSummary } from "../../../api/documents";
import { useNavigator } from "../../../store/nav";
import { openPiece, type Piece, pieceKindOf, PieceTile } from "../../make";
import { SHELF } from "./board-words";
import { ListTile } from "./ListTile";
import { ReadTile } from "./ReadTile";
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
