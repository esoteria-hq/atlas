// The shelves more than one area's board holds: `Made` (Make's own tile, read only) and `Reads`.
// Each opens what it shows: a piece as Make opens it, a read the document.
import { useState } from "react";
import type { ArtifactView } from "../../../../contract/generated";
import type { DocSummary } from "../../../api/documents";
import { openFile, useFilesApi } from "../../../api/published-files";
import { useRepZone } from "../../../api/settings";
import { Icon } from "../../../components/icon";
import { Button } from "../../../components/ui/button";
import { useNavigator } from "../../../store/nav";
import { downloadFile } from "../../files/download";
import {
  KIND_MARK,
  openPiece,
  type Piece,
  PIECE_KIND_WORD,
  pieceKindOf,
  ShelfPiece,
  titleOf,
} from "../../make";
import { DOWNLOAD, SHELF } from "./board-words";
import { ReadTile } from "./ReadTile";
import { Shelf } from "./Shelf";
import { whenSaid } from "./when";

/** Opens a piece as Make's gallery does; a file Make leaves out opens its document or its chat. */
export function useOpenPiece(documents: readonly Pick<DocSummary, "id" | "attachment">[] = []) {
  const navigator = useNavigator();
  return (piece: Pick<Piece, "id" | "versions">) => {
    const face = piece.versions[0];
    if (!face || pieceKindOf(face)) return openPiece(navigator, piece.id);
    const doc = documents.find((one) => one.attachment?.file === face.id);
    if (doc) navigator.go("documents", { id: doc.id });
    else navigator.go("session", { id: face.session_id });
  };
}

/** What was made, each standing as the Library shows it: itself, in its own proportions. */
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
  const zone = useRepZone();
  return (
    <Shelf id="made" label={SHELF.made} count items={made} keyOf={(piece) => piece.id}>
      {(piece) => {
        const face = piece.versions[0];
        if (!face) return null;
        const title = titleOf(face.name);
        const word = PIECE_KIND_WORD[piece.kind];
        return (
          <ShelfPiece
            source={{ as: "file", kind: piece.kind, versions: piece.versions }}
            icon={KIND_MARK[piece.kind]}
            title={title}
            word={word}
            label={title}
            description={[word, whenSaid(face.created_at * 1000, now, zone)].join(", ")}
            button={{ "data-piece": piece.id }}
            onOpen={() => open(piece)}
            keys={<Download file={face} />}
          />
        );
      }}
    </Shelf>
  );
}

/** Saves the newest version, from its corner while the hand or focus is on it. */
function Download({ file }: { file: ArtifactView }) {
  const files = useFilesApi();
  const [saving, setSaving] = useState(false);
  return (
    <span className="absolute top-2 right-2 opacity-0 transition-opacity duration-150 group-focus-within/item:opacity-100 group-hover/item:opacity-100">
      <Button
        type="button"
        variant="quiet"
        size="icon-xs"
        tabIndex={-1}
        disabled={saving}
        aria-label={DOWNLOAD}
        title={DOWNLOAD}
        onClick={() => {
          setSaving(true);
          void downloadFile(files, openFile(file)).finally(() => setSaving(false));
        }}
      >
        <Icon name="download" size="xs" />
      </Button>
    </span>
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
