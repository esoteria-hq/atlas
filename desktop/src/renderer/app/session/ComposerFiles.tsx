// The files on a message: picked with +, pasted into the box, or dropped anywhere in the window.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/AskFiles.tsx.
import { type ClipboardEvent, type RefObject, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { Unsent } from "../../store/unsent";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { PictureViewer, type ViewedPicture, usePicture } from "../files/PictureViewer";
import {
  dragHasFiles,
  drawsPicture,
  filesRefusal,
  isPictureAttachment,
  pastedFiles,
  sizeOf,
  WHAT_ATLAS_TAKES,
} from "../../lib/extras-words";

export interface MessageFiles {
  files: File[];
  /** Why the last files weren't taken, or why the files on the box couldn't go. */
  refusal: string | null;
  add: (more: File[]) => void;
  replace: (at: number, file: File) => void;
  remove: (at: number) => void;
  /** They went with the message. */
  clear: () => void;
  /** They didn't go: they stay on the box, with why. */
  keep: (why: string) => void;
  /** A paste with files puts them on the box; a paste of words stays the field's. */
  onPaste: (event: ClipboardEvent) => void;
}

export function useMessageFiles(unsent: Unsent, sessionId: string | null): MessageFiles {
  const [files, setShown] = useState(() => unsent.files(sessionId));
  const [refusal, setRefusal] = useState<string | null>(null);
  const [shownFor, setShownFor] = useState(sessionId);
  if (shownFor !== sessionId) {
    setShownFor(sessionId);
    setShown(unsent.files(sessionId));
    setRefusal(null);
  }
  const set = (next: File[]) => {
    unsent.setFiles(sessionId, next);
    setShown(next);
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
    replace: (at, file) => {
      if (at < 0 || at >= files.length) return;
      const next = files.map((each, index) => (index === at ? file : each));
      const why = filesRefusal(next);
      setRefusal(why);
      if (!why) set(next);
    },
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

/** The hidden file input a `+` opens: the files the user picks go on the box. */
export function FileInput({
  ref,
  onFiles,
}: {
  ref: RefObject<HTMLInputElement | null>;
  onFiles: (files: File[]) => void;
}) {
  return (
    <input
      ref={ref}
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
  );
}

/** What the `+`'s attach row says: what Atlas takes and how big, as the drop area does. */
export const ATTACH_HINT = `Attach a file. ${WHAT_ATLAS_TAKES}`;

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
      <FileInput ref={pick} onFiles={onFiles} />
      <Button
        type="button"
        variant="faint"
        size="icon"
        aria-label="Attach a file"
        title={ATTACH_HINT}
        disabled={disabled}
        onClick={() => pick.current?.click()}
      >
        <Icon name="plus" size="s" />
      </Button>
    </>
  );
}

export function FileChips({
  files,
  onAppendText,
}: {
  files: MessageFiles;
  onAppendText?: ((prompt: string) => void) | undefined;
}) {
  const [viewing, setViewing] = useState<{ at: number; mode: "view" | "markup" } | null>(null);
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
            key={`${i}:${f.name}:${f.size}`}
            className="inline-flex max-w-[260px] items-center gap-1.5 rounded-[6px] bg-paper-3 py-1 pr-1 pl-2 text-meta"
          >
            {picture ? (
              <PictureChip
                picture={picture.picture}
                onOpen={() => setViewing({ at: shown, mode: "view" })}
              />
            ) : isPictureAttachment(f) ? (
              <HeicChip file={f} at={i} />
            ) : (
              <Icon name="file" size="xs" className="flex-none text-ink-3" />
            )}
            <b className="min-w-0 truncate font-medium">{f.name}</b>
            <small className="flex-none text-ink-3">{sizeOf(f.size)}</small>
            {picture && (
              <Button
                type="button"
                variant="faint"
                size="icon-xs"
                aria-label={`Mark up ${f.name}`}
                title={`Mark up ${f.name}`}
                onClick={() => setViewing({ at: shown, mode: "markup" })}
              >
                <Icon name="pen" size="xs" />
              </Button>
            )}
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
          at={viewing.at}
          initialMode={viewing.mode}
          onMarkup={(output, index) => {
            const target = pictures[index];
            if (target) files.replace(target.at, output.file);
            if (output.prompt) onAppendText?.(output.prompt);
            setViewing(null);
          }}
          onClose={() => setViewing(null)}
        />
      )}
    </div>
  );
}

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

function HeicChip({ file, at }: { file: File; at: number }) {
  const [unreadable, setUnreadable] = useState(false);
  const { attach, bytes, failed } = usePicture(unreadable ? null : localPicture(file, at));
  const showFallback = unreadable || failed || !bytes;
  return (
    <span
      data-heic-preview=""
      aria-label={`HEIC photo: ${file.name}`}
      className="relative flex size-8 flex-none flex-col items-center justify-center overflow-hidden rounded-[6px] bg-paper-2 text-ink-2 shadow-(--shadow-line)"
    >
      {bytes && !unreadable && (
        <img
          ref={attach}
          alt={file.name}
          onError={() => setUnreadable(true)}
          className="size-full object-cover"
        />
      )}
      {showFallback && (
        <span className="flex flex-col items-center justify-center leading-none">
          <Icon name="camera" size="xs" className="size-3 text-ink-2" />
          <span className="text-label font-medium text-ink-3">HEIC</span>
        </span>
      )}
    </span>
  );
}

const layerUp = () => document.querySelector('[role="dialog"], [role="alertdialog"]') !== null;

/** Chromium may not say a drag left; a pointer move (none fires mid-drag) puts the veil out. */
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
      className="pointer-events-none fixed inset-0 z-90 flex flex-col items-center justify-center gap-2.5 bg-[rgba(243,242,244,0.88)] text-center [:root[data-theme='dark']_&]:bg-[rgba(9,9,13,0.86)]"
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
