// A read shown as itself: a document Atlas wrote, its title and first lines; it opens the document.
import type { DocSummary } from "../../../api/documents";
import { Icon } from "../../../components/icon";
import { agoOf } from "../../../lib/time";
import { NEW } from "./board-words";
import { BoardTile, CoverFace, PeekFace } from "./Tile";

const MOST_POINTS = 3;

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
      {...(doc.origin?.from ? { description: doc.origin.from } : {})}
      caption={doc.origin?.from}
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
