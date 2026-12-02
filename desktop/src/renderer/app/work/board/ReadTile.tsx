// A read shown as itself (FIX-SPEC-AREAS 4.2): a document Atlas wrote, its title, then its own first
// lines rising from the tile's foot (the line Atlas wrote with it, wrapped to fill the inset with no
// ellipsis while a line of room is left (fix round 13), then up to three of its points).
// The meta row: the document mark, its age, `New` while it is unread. Raised: where it came from,
// when there is a source. It opens the document.
import type { DocSummary } from "../../../api/documents";
import { Icon } from "../../../components/icon";
import { agoOf } from "../../../lib/time";
import { NEW } from "./board-words";
import { BoardTile, CoverFace, PeekFace } from "./Tile";

/** The most of a document's points the peek holds. */
const MOST_POINTS = 3;

/** The document's own lines for the peek: its line, then its points. */
export const linesOf = (doc: Pick<DocSummary, "line" | "points">): string[] =>
  [doc.line, ...(doc.points ?? []).slice(0, MOST_POINTS)].filter((line) => line.trim() !== "");

export function ReadTile({
  doc,
  now,
  onOpen,
  arrived = false,
}: {
  doc: DocSummary;
  now: number;
  onOpen: () => void;
  arrived?: boolean;
}) {
  const unread = doc.readAt === null;
  const age = agoOf(Date.parse(doc.at), new Date(now));
  const lines = linesOf(doc);
  const mark = (
    <>
      <Icon name="doc" size="xs" className="size-3.5" />
      <span>{age}</span>
      {unread && <span className="font-medium text-ink">{NEW}</span>}
    </>
  );
  return (
    <BoardTile
      tile="read"
      id={doc.id}
      label={unread ? `${doc.title}, unread` : doc.title}
      {...(doc.from ? { description: doc.from } : {})}
      caption={doc.from}
      onOpen={onOpen}
      arrived={arrived}
    >
      {lines.length > 0 ? (
        <PeekFace title={doc.title} meta={mark}>
          {lines.map((line, i) => (
            <span key={i} data-read-line="" className={i === 0 ? "text-ink" : "line-clamp-1"}>
              {line}
            </span>
          ))}
        </PeekFace>
      ) : (
        // No empty peek (E-3): a read with no lines of its own is Make's cover.
        <CoverFace
          title={doc.title}
          kind="document"
          meta={
            <>
              <span>{age}</span>
              {unread && <span className="font-medium text-ink">{NEW}</span>}
            </>
          }
        />
      )}
    </BoardTile>
  );
}
