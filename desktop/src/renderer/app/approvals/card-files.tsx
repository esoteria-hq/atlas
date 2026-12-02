// A card's files (an email's attachments, a Slack message's or a text's files), as tiles: each
// with its size (or where it comes from), a picture opening large over the window (PictureViewer)
// and another file the pane can show opening beside the card's chat (`card-file:` ids,
// api/card-file-sources.ts), and, while the card waits, ✕ that takes it off this send; a file
// Atlas made whose Drive couldn't be read says it goes as the version Atlas made. A file taken off
// leaves the card; what Send sends is the files it still shows (`filesNow`).
import { useState } from "react";
import type { ApprovalCard, CardFile } from "../../../contract/generated";
import { cardFileId } from "../../api/card-file-sources";
import { shownOf } from "../../api/engine-reads";
import { useSources } from "../../api/sources";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { CardEdits } from "../../store/chat";
import { sizeOf } from "../files/file-words";
import { PictureViewer } from "../files/PictureViewer";
import { isPictureNamed, viewedPicture } from "../files/viewed-pictures";
import { usePaneToggle, useSessionId } from "../side-pane/pane-toggle";

/** Which of a card's files it still shows, and the ✕ that takes one off. */
export interface FilesOff {
  /** The positions on the card of the files the rep took off this send. */
  takenOff: readonly number[];
  /** Takes the file at a position off; null when the card can't change now (decided, or its yes
   * under way), so no ✕ shows. */
  takeOff: ((position: number) => void) | null;
}

/** A decided card's files: every one it went with, and no ✕. */
const AS_THEY_WENT: FilesOff = { takenOff: [], takeOff: null };

/** The files a card sends, as the engine shows them. */
const filesOf = (card: ApprovalCard): CardFile[] =>
  card.email?.attached ?? card.slack?.attached ?? card.text_message?.attached ?? [];

/** A card's files as it shows them now (`off`: ✕ while it waits and nothing is `underWay`), and
 * the edit its yes sends of them (`kept`): once the rep took some off, the positions of those
 * still shown, in the card's order; none when they took none off, so an untouched card sends no
 * edit of its files. */
export function filesNow(
  card: ApprovalCard,
  { takenOff, takeOff }: { takenOff: readonly number[]; takeOff: (position: number) => void },
  underWay: boolean,
): { off: FilesOff; kept: CardEdits | undefined } {
  if (card.status !== "pending") return { off: AS_THEY_WENT, kept: undefined };
  const off = { takenOff, takeOff: underWay ? null : takeOff };
  if (takenOff.length === 0) return { off, kept: undefined };
  const kept = filesOf(card).flatMap((_, position) =>
    takenOff.includes(position) ? [] : [position],
  );
  return { off, kept: { files: kept } };
}

/** The card's file tiles, in a list named `label`; nothing once every file is off. */
export function CardFiles({
  card,
  files,
  label,
  off,
}: {
  card: ApprovalCard;
  files: CardFile[];
  label: string;
  off: FilesOff;
}) {
  // A document opens beside the chat, so only in the card's own chat; a picture opens large
  // wherever the card is, with ‹ › to the card's other pictures.
  const inItsChat = useSessionId() === card.session_id;
  const sources = useSources();
  const [viewing, setViewing] = useState<number | null>(null);
  const on = files.flatMap((file, position) =>
    off.takenOff.includes(position) ? [] : [{ file, position }],
  );
  if (on.length === 0) return null;
  const pictures = on.filter(({ file }) => isPictureNamed(file.name));
  return (
    <div className="flex flex-col gap-1.5">
      <ul aria-label={label} className="m-0 flex list-none flex-wrap gap-1.5 p-0">
        {on.map((shown) => {
          const { file, position } = shown;
          const picture = pictures.indexOf(shown);
          return (
            <li key={`${position}:${file.name}`} className="min-w-0">
              <FileTile
                card={card}
                file={file}
                position={position}
                opens={
                  picture >= 0
                    ? { to: "viewer", view: () => setViewing(picture) }
                    : inItsChat && !!shownOf(file.name)
                      ? { to: "pane" }
                      : null
                }
                onTakeOff={off.takeOff && (() => off.takeOff?.(position))}
              />
            </li>
          );
        })}
      </ul>
      {on.map(({ file, position }) => (
        <AsAtlasMade key={`${position}:${file.name}`} file={file} />
      ))}
      {viewing !== null && (
        <PictureViewer
          pictures={pictures.map(({ file, position }) =>
            viewedPicture(sources, {
              id: cardFileId({ cardId: card.id, index: position, name: file.name }),
              name: file.name,
            }),
          )}
          at={viewing}
          onClose={() => setViewing(null)}
        />
      )}
    </div>
  );
}

/** One line for a file Atlas made that goes as the version it made, not as it is in the rep's
 * Drive, because the Drive couldn't be read or the rep removed it there; nothing otherwise. */
function AsAtlasMade({ file }: { file: CardFile }) {
  if (file.drive_state !== "stale" && file.drive_state !== "removed") return null;
  const why =
    file.drive_state === "stale"
      ? "your drive couldn't be read just now"
      : "it was removed from your drive";
  return (
    <p className="m-0 text-meta text-ink-2">
      {file.name} goes as the version Atlas made: {why}.
    </p>
  );
}

const FROM: Record<CardFile["source"], string> = {
  file: "From your files",
  email: "From an email",
  cloud_computer: "From the cloud computer",
  message_file: "Sent in this chat",
  published: "Made by Atlas",
  slack: "From Slack",
};

/** Where a tile's file opens when pressed: beside the chat, large over the window (a picture), or
 * nowhere (null). */
type Opens = { to: "pane" } | { to: "viewer"; view: () => void } | null;

function FileTile({
  card,
  file,
  position,
  opens,
  onTakeOff,
}: {
  card: ApprovalCard;
  file: CardFile;
  position: number;
  opens: Opens;
  onTakeOff: (() => void) | null;
}) {
  const pane = usePaneToggle({
    kind: "file",
    id: cardFileId({ cardId: card.id, index: position, name: file.name }),
    name: file.name,
  });
  const inPane = opens?.to === "pane" && pane.open;
  const face = "flex min-w-0 items-center gap-2 rounded-inset px-2.5 py-1.5 text-meta";
  const words = (
    <>
      <Icon name="file" size="s" className="flex-none text-ink-3" />
      <span className="flex min-w-0 flex-col text-left">
        <span className="truncate text-ink">{file.name}</span>
        <span className="text-faint text-ink-3">
          {file.size !== null ? sizeOf(file.size) : FROM[file.source]}
        </span>
      </span>
    </>
  );
  return (
    <span
      className={cn(
        "flex max-w-[320px] min-w-0 items-center rounded-inset bg-paper-2 shadow-[inset_0_0_0_1px_var(--color-hair)]",
        inPane && "shadow-[inset_0_0_0_1px_var(--color-grow-line)]",
      )}
    >
      {opens ? (
        <button
          data-raw="tile"
          type="button"
          title={file.name}
          aria-label={`${inPane ? "Hide" : "Open"} ${file.name}`}
          onClick={opens.to === "viewer" ? opens.view : pane.toggle}
          className={cn(face, "min-w-0 cursor-pointer hover:bg-paper-3")}
        >
          {words}
        </button>
      ) : (
        <span className={face} title={file.name}>
          {words}
        </span>
      )}
      {onTakeOff && (
        <Button
          type="button"
          variant="faint"
          size="icon-xs"
          className="mr-1 flex-none"
          aria-label={`Take ${file.name} off this send`}
          onClick={onTakeOff}
        >
          <Icon name="x" size="xs" />
        </Button>
      )}
    </span>
  );
}
