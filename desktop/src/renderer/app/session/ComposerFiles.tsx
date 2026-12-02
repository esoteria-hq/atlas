// The files on a message (old Atlas apps/desktop/src/renderer/views/atlas/AskFiles.tsx,
// paper/page-ask.tsx `Attach`, paper/file-drop.tsx; old Atlas ADR-2014, ADR-1007): picked with the
// + key, pasted into the box, or dropped anywhere in the window, where a veil says where they will
// land. The limits are checked before anything goes, each chip says what will go and takes itself
// off, and the files wait with their own session. While Atlas works they go with the message into
// the turn, as words do. Shown only where this Atlas takes files, on a chat's box and Home's.
import { type ClipboardEvent, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { Unsent } from "../../store/unsent";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { PictureViewer, type ViewedPicture, usePicture } from "../files/PictureViewer";
import {
  dragHasFiles,
  drawsPicture,
  filesRefusal,
  pastedFiles,
  sizeOf,
  WHAT_ATLAS_TAKES,
} from "./extras-words";

export interface MessageFiles {
  files: File[];
  /** Why the last files weren't taken, or why the files on the box couldn't go. */
  refusal: string | null;
  add: (more: File[]) => void;
  remove: (at: number) => void;
  /** They went with the message. */
  clear: () => void;
  /** They didn't go: they stay on the box, with why. */
  keep: (why: string) => void;
  /** A paste with files puts them on the box; a paste of words stays the field's. */
  onPaste: (event: ClipboardEvent) => void;
}

export function useMessageFiles(unsent: Unsent, sessionId: string | null): MessageFiles {
  // Each session's own files, kept with its unsent words: another session's come back with it.
  const [files, setShown] = useState(() => unsent.files(sessionId));
  const [refusal, setRefusal] = useState<string | null>(null);
  const [shownFor, setShownFor] = useState(sessionId);
  if (shownFor !== sessionId) {
    setShownFor(sessionId);
    setShown(unsent.files(sessionId));
    setRefusal(null);
  }
  // This session's, even when the call comes after the rep moved to another.
  const set = (next: File[]) => {
    unsent.setFiles(sessionId, next);
    setShown((now) => (shownFor === sessionId ? next : now));
  };
  const add = (more: File[]) => {
    if (more.length === 0) return;
    const next = [...files, ...more];
    const why = filesRefusal(next);
    setRefusal(why);
    if (!why) set(next);
  };
  return {
    files,
    refusal,
    add,
    remove: (at) => {
      set(files.filter((_, i) => i !== at));
      setRefusal(null);
    },
    clear: () => {
      set([]);
      setRefusal(null);
    },
    keep: setRefusal,
    onPaste: (event) => {
      const pasted = pastedFiles(event.clipboardData?.items);
      if (pasted.length === 0) return;
      event.preventDefault();
      add(pasted);
    },
  };
}

/** The + key: it opens the file picker, and its hint says what Atlas takes, as the drop area does. */
export function AttachKey({
  onFiles,
  disabled,
}: {
  onFiles: (files: File[]) => void;
  disabled: boolean;
}) {
  const pick = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={pick}
        type="file"
        multiple
        hidden
        tabIndex={-1}
        aria-label="Files to attach"
        onChange={(event) => {
          onFiles(Array.from(event.target.files ?? []));
          event.target.value = "";
        }}
      />
      <Button
        type="button"
        variant="faint"
        size="icon"
        aria-label="Attach a file"
        title={`Attach a file. ${WHAT_ATLAS_TAKES}`}
        disabled={disabled}
        onClick={() => pick.current?.click()}
      >
        <Icon name="plus" size="s" />
      </Button>
    </>
  );
}

/** The files on the box, each with its size and an x (a picture with itself, which opens large),
 * and why a file wasn't taken. */
export function FileChips({ files }: { files: MessageFiles }) {
  const [viewing, setViewing] = useState<number | null>(null);
  if (files.files.length === 0 && !files.refusal) return null;
  const pictures = files.files.flatMap((file, at) =>
    drawsPicture(file.type) ? [{ at, picture: localPicture(file, at) }] : [],
  );
  return (
    <div className="flex flex-wrap items-center gap-1.5 px-3.5 pt-2">
      {files.files.map((f, i) => {
        const shown = pictures.findIndex((each) => each.at === i);
        const picture = pictures[shown];
        return (
          <span
            // By place too: the same file can be picked twice.
            key={`${i}:${f.name}:${f.size}`}
            className="inline-flex max-w-[260px] items-center gap-1.5 rounded-[6px] bg-paper-3 py-1 pr-1 pl-2 text-meta"
          >
            {picture ? (
              <PictureChip picture={picture.picture} onOpen={() => setViewing(shown)} />
            ) : (
              <Icon name="file" size="xs" className="flex-none text-ink-3" />
            )}
            <b className="min-w-0 truncate font-medium">{f.name}</b>
            <small className="flex-none text-ink-3">{sizeOf(f.size)}</small>
            <Button
              type="button"
              variant="faint"
              size="icon-xs"
              aria-label={`Take ${f.name} off the message`}
              onClick={() => files.remove(i)}
            >
              <Icon name="x" size="xs" />
            </Button>
          </span>
        );
      })}
      {files.refusal && <span className="text-faint text-ink-3">{files.refusal}</span>}
      {viewing !== null && pictures.length > 0 && (
        <PictureViewer
          pictures={pictures.map((each) => each.picture)}
          at={viewing}
          onClose={() => setViewing(null)}
        />
      )}
    </div>
  );
}

/** A picture on the box, read from the file the rep picked. */
const localPicture = (file: File, at: number): ViewedPicture => ({
  key: `local:${at}:${file.name}:${file.size}:${file.lastModified}`,
  name: file.name,
  mediaType: file.type,
  read: async () => new Uint8Array(await file.arrayBuffer()),
});

function PictureChip({ picture, onOpen }: { picture: ViewedPicture; onOpen: () => void }) {
  const { attach, bytes } = usePicture(picture);
  return (
    <button
      data-raw="tile"
      type="button"
      aria-label={`Open ${picture.name}`}
      onClick={onOpen}
      className="block size-8 flex-none overflow-hidden rounded-[6px] bg-well"
    >
      {bytes && <img ref={attach} alt={picture.name} className="size-full object-cover" />}
    </button>
  );
}

/** A layer (⌘K, a drawer, a confirm) owns the window: the page under it takes no drop. */
const layerUp = () => document.querySelector('[role="dialog"], [role="alertdialog"]') !== null;

/** Files dropped anywhere in the window land on the box, and the box takes focus. While they are
 * dragged over it, the page goes quiet under a veil that says so. A drag of words or a link stays
 * the page's, and nothing is claimed while a layer owns the window. Chromium doesn't always say a
 * drag left, so a pointer moving again (no mouse event fires during a drag) puts the veil out. */
export function FileDrop({
  onFiles,
  onDropped,
}: {
  onFiles: (files: File[]) => void;
  onDropped: () => void;
}) {
  const [over, setOver] = useState(false);
  const take = useRef({ onFiles, onDropped });
  useEffect(() => {
    take.current = { onFiles, onDropped };
  });
  useEffect(() => {
    let depth = 0;
    const claims = (event: DragEvent) => dragHasFiles(event.dataTransfer) && !layerUp();
    const reset = () => {
      depth = 0;
      setOver(false);
    };
    const onEnter = (event: DragEvent) => {
      if (!claims(event)) return;
      depth += 1;
      setOver(true);
    };
    const onLeave = (event: DragEvent) => {
      if (!dragHasFiles(event.dataTransfer)) return;
      depth = Math.max(0, depth - 1);
      if (depth === 0) setOver(false);
    };
    const onOver = (event: DragEvent) => {
      if (!claims(event)) return;
      // Prevented on both dragover and drop, or the drop is a navigation to the file.
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
      depth = Math.max(depth, 1);
      setOver(true);
    };
    const onDrop = (event: DragEvent) => {
      reset();
      if (!claims(event)) return;
      event.preventDefault();
      take.current.onFiles(Array.from(event.dataTransfer?.files ?? []));
      take.current.onDropped();
    };
    const listening = new AbortController();
    const on = { signal: listening.signal };
    window.addEventListener("dragenter", onEnter, on);
    window.addEventListener("dragleave", onLeave, on);
    window.addEventListener("dragover", onOver, on);
    window.addEventListener("drop", onDrop, on);
    window.addEventListener("dragend", reset, on);
    window.addEventListener("pointermove", reset, on);
    window.addEventListener("pointerdown", reset, on);
    return () => {
      listening.abort();
      setOver(false);
    };
  }, []);
  if (!over) return null;
  return createPortal(
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 z-90 flex flex-col items-center justify-center gap-2.5 bg-[rgba(244,242,236,0.88)] text-center"
    >
      <span className="grid size-12 place-items-center rounded-[14px] bg-paper-3 text-ink-2">
        <Icon name="upload" />
      </span>
      <b>Drop to attach to your message</b>
      <span className="text-faint text-ink-3">{WHAT_ATLAS_TAKES}</span>
    </div>,
    document.body,
  );
}
