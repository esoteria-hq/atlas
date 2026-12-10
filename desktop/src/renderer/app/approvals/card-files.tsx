// A card's files as tiles, each with ✕ to take it off this send while the card waits.
import { useState } from "react";
import type { ApprovalCard, CardFile } from "../../../contract/generated";
import { cardFileId } from "../../api/card-file-sources";
import { shownOf } from "../../api/engine-reads";
import { useFilesApi } from "../../api/published-files";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { CardEdits } from "../../store/chat";
import { sizeOf } from "../files/file-words";
import { PictureViewer } from "../files/PictureViewer";
import { isPictureNamed, viewedPicture } from "../files/viewed-pictures";
import { usePaneToggle, useSessionId } from "../side-pane/pane-toggle";

export interface FilesOff {
  /** The positions on the card of the files the user took off this send. */
  takenOff: readonly number[];
  /** Takes the file at a position off; null when the card can't change now, so no ✕ shows. */
  takeOff: ((position: number) => void) | null;
}

const AS_THEY_WENT: FilesOff = { takenOff: [], takeOff: null };

function filesOf(card: ApprovalCard): CardFile[] {
  const { body } = card;
  if (body.kind === "email.send") return body.email.attached ?? [];
  if (body.kind === "slack.send") return body.slack.attached ?? [];
  if (body.kind === "imessage.send") return body.text_message.attached ?? [];
  return [];
}

/** `kept`: the positions still shown, in the card's order, once the user took some off; none when
 * they took none off, so an untouched card sends no edit of its files. */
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

/** Each file on `card` by where it comes from, its name, its size and which of the files alike
 * it is, so a file the user took off stays the same file on a newer version of the card. */
export function fileKeys(card: ApprovalCard): string[] {
  const seen = new Map<string, number>();
  return filesOf(card).map((file) => {
    const alike = `${file.source}:${file.name}:${file.size ?? "?"}`;
    const nth = seen.get(alike) ?? 0;
    seen.set(alike, nth + 1);
    return `${alike}#${nth}`;
  });
}

/** The positions on `card` of the files the user took off (`off`, by `fileKeys`); a file `card` no
 * longer has is gone from them, and one Atlas added stays on. */
export const positionsOf = (card: ApprovalCard, off: readonly string[]): number[] =>
  fileKeys(card).flatMap((key, position) => (off.includes(key) ? [position] : []));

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
  const inItsChat = useSessionId() === card.session_id;
  const filesApi = useFilesApi();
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
            viewedPicture(filesApi, {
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
